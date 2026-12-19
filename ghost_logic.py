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


def rank_ghosts(summary=None, sanity=None, found=(), ruled_out=()):
    """
    summary    CadenceTracker.summary() dict, or None
    sanity     average team sanity (%) when the hunt began, or None
    found      evidence types the player has confirmed
    ruled_out  evidence types the player has ruled out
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

        if g["name"] == "The Mimic":
            score *= 0.5                           # rare, and copies others
        results.append({"name": g["name"], "score": score, "reasons": reasons,
                        "note": g["note"], "evidence": g["evidence"]})

    total = sum(r["score"] for r in results) or 1.0
    for r in results:
        r["share"] = 100.0 * r["score"] / total
    results.sort(key=lambda r: r["score"], reverse=True)
    return results
