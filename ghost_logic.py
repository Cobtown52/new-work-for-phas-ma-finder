"""
Phase 3 logic: footstep onset detection, cadence -> speed, and ghost ranking.
Pure Python/numpy (no GUI, no audio device) so it can be unit-tested.
"""
import math
from collections import deque

import numpy as np

from ghost_data import GHOSTS, LOS_MAX_MULT

STANDARD_SPEED = 1.7        # m/s
DEFAULT_CAL_BPM = 115.0     # footsteps/min a 1.7 m/s ghost makes (sources say 115-120)
MIN_STEP_INTERVAL = 0.16    # s   (fastest plausible ghost ~3.7 m/s)
MAX_STEP_INTERVAL = 1.6     # s   (~0.4 m/s)
SPEED_TOL = 0.07            # relative tolerance for speed matching


# --------------------------------------------------------------------------
# Footstep onset detection
# --------------------------------------------------------------------------
class OnsetDetector:
    """Finds sharp sound onsets with ~5 ms timing, using stream (sample) time."""
    FRAME = 240  # samples; 5 ms at 48 kHz

    def __init__(self, sample_rate=48000, min_abs=0.004, refractory=0.17):
        self.sr = sample_rate
        self.frame_dur = self.FRAME / sample_rate
        self.min_abs = min_abs
        self.refractory = refractory
        self.ratio = 3.5              # onset must be this many x above the floor
        self.floor = 0.002
        self.prev = deque([0.0, 0.0, 0.0], maxlen=3)
        self.carry = np.zeros(0, dtype=np.float32)
        self.t = 0.0                  # stream time at start of next frame
        self.last_onset = -1e9

    def process(self, chunk):
        x = np.concatenate((self.carry, np.asarray(chunk, dtype=np.float32)))
        n = len(x) // self.FRAME
        self.carry = x[n * self.FRAME:]
        if n == 0:
            return []
        frames = x[:n * self.FRAME].reshape(n, self.FRAME)
        env = np.sqrt(np.mean(frames * frames, axis=1))
        onsets = []
        for e in env:
            e = float(e)
            thr = max(self.min_abs, self.floor * self.ratio)
            prev = sum(self.prev) / 3.0
            if e > thr and e > prev * 1.8 and (self.t - self.last_onset) >= self.refractory:
                onsets.append(self.t)
                self.last_onset = self.t
            # floor falls fast, rises slowly -> tracks the quiet baseline
            self.floor += (e - self.floor) * (0.2 if e < self.floor else 0.004)
            self.prev.append(e)
            self.t += self.frame_dur
        return onsets


# --------------------------------------------------------------------------
# Cadence -> speed
# --------------------------------------------------------------------------
def bpm_to_speed(bpm, cal_bpm=DEFAULT_CAL_BPM):
    """Step cadence is ~proportional to speed: cal_bpm steps/min == 1.7 m/s."""
    return STANDARD_SPEED * bpm / cal_bpm


class CadenceTracker:
    WINDOW = 8   # onsets per estimate

    def __init__(self):
        self.reset()

    def reset(self):
        self.onsets = []
        self.readings = []   # (stream_time, bpm)

    def add(self, t):
        self.onsets.append(t)
        if len(self.onsets) < self.WINDOW:
            return
        iv = np.diff(np.array(self.onsets[-self.WINDOW:]))
        m = float(np.median(iv))
        if not (MIN_STEP_INTERVAL <= m <= MAX_STEP_INTERVAL):
            return
        good = iv[np.abs(iv - m) <= 0.15 * m]
        if len(good) < 0.7 * len(iv):      # steps must be steady to count
            return
        self.readings.append((self.onsets[-1], 60.0 / float(np.median(good))))

    @property
    def steps(self):
        return len(self.onsets)

    def latest(self, cal_bpm=DEFAULT_CAL_BPM):
        if not self.readings:
            return None
        bpm = self.readings[-1][1]
        return bpm, bpm_to_speed(bpm, cal_bpm)

    def summary(self, cal_bpm=DEFAULT_CAL_BPM):
        if len(self.readings) < 3:
            return None
        sp = [bpm_to_speed(b, cal_bpm) for _, b in self.readings]
        return {
            "n": len(sp), "speeds": sp,
            "start": float(np.median(sp[:5])),
            "median": float(np.median(sp)),
            "min": float(min(sp)), "max": float(max(sp)),
        }


# --------------------------------------------------------------------------
# Live step monitor (always on): steps/sec, speed-up ratio, line-of-sight ramps
# --------------------------------------------------------------------------
class StepMonitor:
    """
    Tracks footstep rate continuously. A 'run' is a stretch of steps with no gap longer
    than GAP_RESET seconds; each run gets its own baseline (its first steady steps), so
    speed-ups are measured relative to how that ghost started walking.
    """
    GAP_RESET = 2.0      # s of silence that ends a run
    SMOOTH = 3           # intervals used for the live rate (median -> ignores one bad step)
    SPEEDUP_ON = 1.12    # ratio that counts as "speeding up"
    LOS_MAX = 1.65      # ghosts cap at ~1.65x their base speed with line of sight
    HISTORY_S = 120.0

    def __init__(self):
        self.reset()

    def reset(self):
        self.onsets = []
        self.run_start = 0
        self.points = []          # (t, steps_per_sec) for the chart
        self.baseline = None      # steps/sec at the start of the current run
        self.rate = None
        self.ratio = 1.0
        self.peak_ratio = 1.0
        self.peak_rate = None
        self.run_peak = 1.0       # highest ratio this run (does not reset on slow-down)
        self.events = []          # (stream_time, text)
        self.runs = []            # finished/ongoing run summaries
        self._speeding = False
        self._jumped = False
        self._announced_max = False
        self._rows = []           # (t, interval, rate, ratio) for CSV export

    @property
    def steps(self):
        return len(self.onsets)

    @property
    def run_steps(self):
        return len(self.onsets) - self.run_start

    def _log(self, t, text):
        self.events.append((t, text))

    def add(self, t):
        if self.onsets and t - self.onsets[-1] > self.GAP_RESET:
            self._end_run()
            self.run_start = len(self.onsets)
            self.baseline = None
            self.ratio = 1.0
            self.peak_ratio = 1.0
            self.run_peak = 1.0
            self._speeding = False
            self._jumped = False
            self._announced_max = False
        prev = self.onsets[-1] if self.onsets else None
        self.onsets.append(t)
        run = self.onsets[self.run_start:]
        if len(run) < 3:
            return
        iv_all = np.diff(run)
        recent = iv_all[-self.SMOOTH:]
        recent = recent[(recent >= MIN_STEP_INTERVAL) & (recent <= MAX_STEP_INTERVAL)]
        if len(recent) == 0:
            return
        rate = 1.0 / float(np.median(recent))
        self.rate = rate
        self.points.append((t, rate))
        while self.points and t - self.points[0][0] > self.HISTORY_S:
            self.points.pop(0)

        if self.baseline is None:
            if len(iv_all) >= 4:      # first 4 intervals of the run = how it started
                first = iv_all[:4]
                first = first[(first >= MIN_STEP_INTERVAL) & (first <= MAX_STEP_INTERVAL)]
                if len(first):
                    self.baseline = 1.0 / float(np.median(first))
                    self.peak_rate = rate
                    self.runs.append({"start": run[0], "baseline": self.baseline, "peak_ratio": 1.0, "steps": len(run)})
                    self._log(run[0], f"run started at {self.baseline:.2f} steps/s")
            self._rows.append((t, (t - prev) if prev else 0.0, rate, 1.0))
            return

        self.ratio = rate / self.baseline
        self._rows.append((t, (t - prev) if prev else 0.0, rate, self.ratio))
        if self.ratio > self.peak_ratio:
            self.peak_ratio = self.ratio
            self.peak_rate = rate
        self.run_peak = max(self.run_peak, self.ratio)
        if self.runs:
            self.runs[-1]["peak_ratio"] = self.run_peak
            self.runs[-1]["steps"] = len(run)

        # --- events ---
        jump = False
        if len(iv_all) >= 6:
            before = 1.0 / float(np.median(iv_all[-6:-3]))
            jump = rate / before >= 1.8
        if jump and not self._jumped:
            self._jumped = True
            self._speeding = True
            self._announced_max = True
            self._log(t, f"sudden jump  x{rate / before:.2f}  (not a gradual line-of-sight ramp)")
        elif not self._speeding and self.ratio >= self.SPEEDUP_ON:
            self._speeding = True
            self._log(t, f"speeding up  x{self.ratio:.2f}")
        if (self._speeding and not self._announced_max
                and self.LOS_MAX * 0.94 <= self.ratio <= self.LOS_MAX * 1.12):
            self._announced_max = True
            self._log(t, f"at the x{self.LOS_MAX:.2f} line-of-sight cap  (x{self.ratio:.2f})")
        if self._speeding and self.peak_ratio >= 1.2 and self.ratio <= 0.85 * self.peak_ratio:
            self._speeding = False
            self._jumped = False
            self._announced_max = False
            self._log(t, f"slowed back down  x{self.ratio:.2f}  (lost line of sight?)")
            self.peak_ratio = self.ratio

    def _end_run(self):
        pass

    def state(self):
        """Short human text for the current trend."""
        if self.baseline is None:
            return "measuring…"
        if self.ratio > self.LOS_MAX * 1.12:
            return "above normal line-of-sight speed-up"
        if self.ratio >= self.LOS_MAX * 0.94:
            return "at line-of-sight max"
        if self.ratio >= self.SPEEDUP_ON:
            return "speeding up"
        if self.ratio <= 0.88:
            return "slowing down"
        return "steady"

    def rows(self):
        return list(self._rows)


# --------------------------------------------------------------------------
# Ghost ranking
# --------------------------------------------------------------------------
def _intervals(g, with_los):
    out = []
    mult = LOS_MAX_MULT if (with_los and g["los"]) else 1.0
    for b in g["speeds"]:
        out.append((b * (1 - SPEED_TOL), b * mult * (1 + SPEED_TOL)))
    if g["speed_range"]:
        lo, hi = g["speed_range"]
        out.append((lo * (1 - SPEED_TOL), hi * mult * (1 + SPEED_TOL)))
    return out


def _fit(v, intervals):
    """1.0 when v is inside an allowed band, falling off smoothly outside."""
    best = 1e9
    for lo, hi in intervals:
        if v < lo:
            d = (lo - v) / lo
        elif v > hi:
            d = (v - hi) / hi
        else:
            d = 0.0
        best = min(best, d)
    return math.exp(-0.5 * (best / SPEED_TOL) ** 2)


# Ghosts whose hunt START speed can legitimately differ from one hunt to the next
VARIES_BETWEEN_HUNTS = {
    "Thaye", "Hantu", "Moroi", "Deogen", "Deildegast", "Jinn", "Raiju", "The Twins",
    "Dayan", "Gallu", "Obambo", "Kormos", "The Mimic",
}


def thaye_sanity_limit(speed):
    """Thaye's hunt threshold falls with age as its speed falls (75%/2.75 -> 15%/1.0).
    Linear interpolation between those two published endpoints (an approximation)."""
    age = min(1.0, max(0.0, (2.75 - speed) / 1.75))
    return 75.0 - 60.0 * age


def rank_ghosts(summary=None, sanity=None, found=(), ruled_out=(), history=()):
    """
    summary    CadenceTracker.summary() dict, or None
    sanity     average team sanity (%) when the hunt began, or None
    found      evidence types the player has confirmed
    ruled_out  evidence types the player has ruled out
    history    start speeds (m/s) of earlier hunts this contract, oldest first
    Returns a list of dicts sorted best-first: name, score, share, reasons, note.
    """
    found, ruled_out = set(found), set(ruled_out)
    results = []
    for g in GHOSTS:
        real = set(g["evidence"])
        shown = real | ({"Ghost Orbs"} if g["name"] == "The Mimic" else set())
        reasons = []
        if found - shown:
            continue                              # missing a confirmed evidence
        if ruled_out & shown:
            continue                              # has an evidence that was ruled out
        score = 1.0

        if summary:
            s_start = _fit(summary["start"], _intervals(g, False))
            s_all = float(np.mean([_fit(v, _intervals(g, True)) for v in summary["speeds"]]))
            sp = 0.55 * s_start + 0.45 * s_all
            score *= max(sp, 0.01)
            if sp >= 0.8:
                reasons.append("speed fits")
            elif sp < 0.3:
                reasons.append("speed doesn't fit")
            else:
                reasons.append("speed partly fits")

        if sanity is not None:
            if sanity > g["hunt_max"]:
                score *= 0.5 if g["any_sanity"] else 0.12
                reasons.append(f"hunted at {sanity:g}% (> {g['hunt_max']}%)")
            else:
                reasons.append("sanity OK")

        # Thaye ages: threshold and speed fall together, and later hunts are slower.
        if g["name"] == "Thaye" and summary and sanity is not None:
            lim = thaye_sanity_limit(summary["start"])
            if sanity > lim + 8:
                score *= 0.15
                reasons.append(f"at this speed Thaye's limit is ~{lim:.0f}%")
            else:
                reasons.append("sanity matches its age")
        hist = [h for h in history if h]
        if summary and hist:
            allh = hist + [summary["start"]]
            spread = max(allh) - min(allh)
            if g["name"] == "Thaye" and len(allh) >= 2 and allh[-1] < allh[0] - 0.2:
                score *= 2.5
                reasons.append("speed falling hunt to hunt (aging)")
            elif g["name"] not in VARIES_BETWEEN_HUNTS and spread > 0.35:
                score *= 0.2
                reasons.append("start speed changed between hunts")

        if g["name"] == "The Mimic":
            score *= 0.5                           # rare, and copies others
        results.append({"name": g["name"], "score": score, "reasons": reasons,
                        "note": g["note"], "evidence": g["evidence"]})

    total = sum(r["score"] for r in results) or 1.0
    for r in results:
        r["share"] = 100.0 * r["score"] / total
    results.sort(key=lambda r: r["score"], reverse=True)
    return results
