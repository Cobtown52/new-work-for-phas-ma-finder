import csv
import queue
import sys
import threading
import time
from collections import deque
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox

import numpy as np
import soundcard as sc

from ghost_data import EVIDENCE
from ghost_logic import (OnsetDetector, CadenceTracker, StepMonitor, rank_ghosts,
                         bpm_to_speed, DEFAULT_CAL_BPM, STANDARD_SPEED)

APP_TITLE = "Phasmo Auto-ID — Phase 3.3"
SAMPLE_RATE = 48000
CHUNK_SECONDS = 0.10
UI_REFRESH_MS = 100
EVENT_COOLDOWN = 0.65
HOTKEY_HUNT = 0x77   # F8: hunt started / hunt ended (works while Phasmophobia has focus)
HOTKEY_RESET = 0x78  # F9: clear the current hunt
EVIDENCE_SHORT = {"EMF Level 5": "EMF 5", "Spirit Box": "Spirit Box", "Ultraviolet": "UV",
                  "Ghost Orbs": "Orbs", "Ghost Writing": "Writing", "Freezing": "Freezing", "DOTS": "DOTS"}

class AudioApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("760x880")
        self.root.minsize(660, 720)
        self.root.attributes("-topmost", True)

        self.audio_queue = queue.Queue(maxsize=5)
        self.stop_event = threading.Event()
        self.capture_thread = None
        self.running = False
        self.last_event_time = 0.0
        self.last_sustained_event_time = 0.0
        self.last_cadence_report_time = 0.0
        self.energy_history = deque(maxlen=30)
        self.event_times = deque(maxlen=20)
        self.was_above_burst = False
        self.noise_floor = 0.002
        self.last_wave = np.zeros(240, dtype=np.float32)
        self.last_metrics = {"rms": 0.0, "peak": 0.0, "zcr": 0.0, "centroid": 0.0}
        self.events = deque(maxlen=100)
        self._shown_events = -1
        self._shown_top = None

        # Phase 3: ghost identification state
        self.onset_queue = queue.Queue()          # precise footstep onset times (stream clock)
        self.onset_ratio = 3.5
        self.tracker = CadenceTracker()
        self.monitor = StepMonitor()
        self.hunt_history = []            # start pace (steps/min) of each finished hunt
        self._current_in_history = False
        self._monitor_sig = None
        self.hunting = False
        self._key_state = {}
        self._ghost_sig = None
        self._last_onset_wall = 0.0
        self._results = []

        self._build_ui()
        self.refresh_devices()
        self.root.after(UI_REFRESH_MS, self.update_ui)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def _build_ui(self):
        pad = {"padx": 12, "pady": 5}
        ttk.Label(self.root, text="PHASMO AUTO-ID", font=("Segoe UI", 17, "bold")).pack(pady=(12, 0))
        ttk.Label(self.root, text="Phase 3 • Footstep pace + hunt details → ranked ghost suspects (experimental)", foreground="#666").pack(pady=(0, 10))

        nb = ttk.Notebook(self.root)
        nb.pack(fill="both", expand=True)
        tab = ttk.Frame(nb)
        ghost_tab = ttk.Frame(nb)
        nb.add(tab, text="  Audio  ")
        monitor_tab = ttk.Frame(nb)
        nb.add(monitor_tab, text="  Step Monitor  ")
        nb.add(ghost_tab, text="  Ghost ID  ")
        self._build_monitor_tab(monitor_tab)
        self._build_ghost_tab(ghost_tab)

        device_frame = ttk.LabelFrame(tab, text="Audio input")
        device_frame.pack(fill="x", **pad)
        self.device_var = tk.StringVar()
        self.device_box = ttk.Combobox(device_frame, textvariable=self.device_var, state="readonly")
        self.device_box.pack(side="left", fill="x", expand=True, padx=8, pady=8)
        ttk.Button(device_frame, text="Refresh", command=self.refresh_devices).pack(side="left", padx=8)

        controls = ttk.Frame(tab)
        controls.pack(fill="x", **pad)
        self.start_button = ttk.Button(controls, text="Start capture", command=self.start_capture)
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(controls, text="Stop", command=self.stop_capture, state="disabled")
        self.stop_button.pack(side="left", padx=8)
        self.status_var = tk.StringVar(value="Stopped")
        ttk.Label(controls, textvariable=self.status_var).pack(side="right")

        meter = ttk.LabelFrame(tab, text="Live signal")
        meter.pack(fill="x", **pad)
        self.rms_var = tk.StringVar(value="RMS: 0.0000")
        self.peak_var = tk.StringVar(value="Peak: 0.0000")
        self.features_var = tk.StringVar(value="Zero crossings: 0.00  •  Spectral centroid: 0 Hz")
        ttk.Label(meter, textvariable=self.rms_var).pack(anchor="w", padx=8, pady=(5, 0))
        self.level = ttk.Progressbar(meter, maximum=100, mode="determinate")
        self.level.pack(fill="x", padx=8, pady=5)
        ttk.Label(meter, textvariable=self.peak_var).pack(anchor="w", padx=8)
        ttk.Label(meter, textvariable=self.features_var, foreground="#555").pack(anchor="w", padx=8, pady=(0, 6))

        behavior = ttk.LabelFrame(tab, text="Repeated-event analysis")
        behavior.pack(fill="x", **pad)
        self.cadence_var = tk.StringVar(value="Cadence: waiting for repeated events")
        self.regularity_var = tk.StringVar(value="Timing consistency: not enough events")
        self.confidence_var = tk.StringVar(value="Pattern confidence: waiting for more events")
        self.speed_var = tk.StringVar(value="Movement speed: see the Ghost ID tab (mark a hunt with F8)")
        ttk.Label(behavior, textvariable=self.cadence_var).pack(anchor="w", padx=8, pady=(6, 2))
        ttk.Label(behavior, textvariable=self.regularity_var).pack(anchor="w", padx=8, pady=2)
        ttk.Label(behavior, textvariable=self.confidence_var).pack(anchor="w", padx=8, pady=2)
        ttk.Label(behavior, textvariable=self.speed_var, foreground="#555").pack(anchor="w", padx=8, pady=(2, 6))

        event_frame = ttk.LabelFrame(tab, text="Detected audio patterns")
        event_frame.pack(fill="both", expand=True, **pad)
        self.event_list = tk.Listbox(event_frame, height=10, font=("Consolas", 10))
        self.event_list.pack(fill="both", expand=True, padx=8, pady=8)

        timeline_frame = ttk.LabelFrame(tab, text="Recent audio activity")
        timeline_frame.pack(fill="x", **pad)
        self.wave_canvas = tk.Canvas(timeline_frame, height=75, background="#101820", highlightthickness=0)
        self.wave_canvas.pack(fill="x", padx=8, pady=8)

        ttk.Label(
            tab,
            text=("Phase 3.3 experimental. Audio timing is only a clue: player footsteps, Parabolic Microphone pings and game effects can look like ghost steps. "
                  "Ghost ID gives a ranked shortlist, never a confirmation. No audio is saved or uploaded."),
            wraplength=610, justify="left", foreground="#555"
        ).pack(fill="x", padx=14, pady=(2, 12))

    def refresh_devices(self):
        try:
            devices = [m for m in sc.all_microphones(include_loopback=True) if getattr(m, "isloopback", False)]
            self.devices = devices
            names = [d.name for d in devices]
            self.device_box["values"] = names
            if names and self.device_var.get() not in names:
                self.device_var.set(names[0])
            if not names:
                self.device_var.set("")
                self.status_var.set("No loopback devices found")
        except Exception as exc:
            messagebox.showerror("Audio devices", str(exc))

    def start_capture(self):
        if self.running:
            return
        name = self.device_var.get()
        device = next((d for d in self.devices if d.name == name), None)
        if device is None:
            messagebox.showwarning("Select audio output", "Choose your headphones or playback device first.")
            return
        self.stop_event.clear()
        self._reset_hunt_state()
        self.monitor.reset()
        self._monitor_sig = None
        self._drain_onsets()
        self.running = True
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.status_var.set("Listening")
        self.capture_thread = threading.Thread(target=self.capture_loop, args=(device,), daemon=True)
        self.capture_thread.start()

    def stop_capture(self):
        if self.hunting:
            self.toggle_hunt(force_end=True)
        self.stop_event.set()
        self.running = False
        self.start_button.configure(state="normal")
        self.stop_button.configure(state="disabled")
        self.status_var.set("Stopped")

    def capture_loop(self, device):
        frames = int(SAMPLE_RATE * CHUNK_SECONDS)
        detector = OnsetDetector(SAMPLE_RATE)   # ~5 ms footstep timing (stream clock)
        try:
            # One persistent stream instead of opening/closing the loopback
            # device every chunk, which caused gaps and extra latency.
            with device.recorder(samplerate=SAMPLE_RATE, channels=2) as rec:
                while not self.stop_event.is_set():
                    audio = rec.record(numframes=frames)
                    if audio is None or len(audio) == 0:
                        continue
                    audio = np.asarray(audio, dtype=np.float32)
                    mono = audio.mean(axis=1) if audio.ndim > 1 else audio
                    mono = np.nan_to_num(mono)
                    detector.ratio = self.onset_ratio
                    for onset_time in detector.process(mono):
                        self.onset_queue.put(onset_time)
                    metrics = self.analyze(mono)
                    packet = (mono[::max(1, len(mono)//240)][:240].copy(), metrics, time.time())
                    try:
                        self.audio_queue.put_nowait(packet)
                    except queue.Full:
                        try:
                            self.audio_queue.get_nowait()
                            self.audio_queue.put_nowait(packet)
                        except queue.Empty:
                            pass
        except Exception as exc:
            try:
                self.audio_queue.put_nowait(("ERROR", str(exc), time.time()))
            except queue.Full:
                pass
        finally:
            self.running = False

    def analyze(self, x):
        if len(x) == 0:
            return {"rms": 0.0, "peak": 0.0, "zcr": 0.0, "centroid": 0.0}
        rms = float(np.sqrt(np.mean(x * x)))
        peak = float(np.max(np.abs(x)))
        zcr = float(np.mean(np.abs(np.diff(np.signbit(x)))))
        window = np.hanning(len(x))
        spectrum = np.abs(np.fft.rfft(x * window))
        freqs = np.fft.rfftfreq(len(x), 1.0 / SAMPLE_RATE)
        total = float(spectrum.sum())
        centroid = float((freqs * spectrum).sum() / total) if total > 1e-9 else 0.0
        return {"rms": rms, "peak": peak, "zcr": zcr, "centroid": centroid}

    def classify_pattern(self, metrics, now):
        """Analyze repeated transient timing; never treat it as confirmed footsteps."""
        rms = metrics["rms"]
        self.energy_history.append(rms)
        if len(self.energy_history) < 8:
            return

        recent = list(self.energy_history)
        baseline = max(0.0015, float(np.percentile(recent, 35)))
        self.noise_floor = 0.95 * self.noise_floor + 0.05 * baseline
        threshold = max(0.008, self.noise_floor * 2.8)
        above = rms > threshold and metrics["peak"] > max(0.025, threshold * 1.8)

        # A single onset is recorded once, even if it spans several audio chunks.
        if above and not self.was_above_burst and now - self.last_event_time >= 0.20:
            self.event_times.append(now)
            self.last_event_time = now
            stamp = time.strftime("%H:%M:%S", time.localtime(now))
            self.events.appendleft(f"{stamp}  Impact-like onset detected  [unclassified]")
        self.was_above_burst = above

        # Keep a short rolling window so old sounds do not dominate current cadence.
        while self.event_times and now - self.event_times[0] > 10.0:
            self.event_times.popleft()

        if len(self.event_times) < 2:
            self.cadence_var.set("Cadence: waiting for repeated impacts")
            self.regularity_var.set("Timing consistency: not enough intervals")
            self.confidence_var.set("Pattern confidence: insufficient data")
        else:
            times = np.asarray(self.event_times, dtype=float)
            raw_intervals = np.diff(times)
            # Exclude near-duplicates and long gaps; these are not useful for a short cadence.
            intervals = raw_intervals[(raw_intervals >= 0.25) & (raw_intervals <= 3.5)]
            if len(intervals) == 0:
                self.cadence_var.set("Cadence: collecting separated impacts")
                self.regularity_var.set("Timing consistency: insufficient separated events")
                self.confidence_var.set("Pattern confidence: insufficient data")
            else:
                median_gap = float(np.median(intervals))
                mean_gap = float(np.mean(intervals))
                cv = float(np.std(intervals) / mean_gap) if mean_gap > 1e-9 else 1.0
                rate = 60.0 / median_gap if median_gap > 1e-9 else 0.0
                self.cadence_var.set(
                    f"Cadence: {rate:.1f} impacts/min  •  Median gap: {median_gap:.2f} s  •  {len(intervals)} interval(s)"
                )

                if len(intervals) < 2:
                    consistency = "Not enough intervals yet"
                    candidate = False
                elif cv < 0.20:
                    consistency = "Regular timing"
                    candidate = True
                elif cv < 0.45:
                    consistency = "Some timing variation"
                    candidate = True
                else:
                    consistency = "Irregular timing"
                    candidate = False
                self.regularity_var.set(f"Timing consistency: {consistency}  (variation {cv:.2f})")

                # Confidence is deliberately capped at MODERATE: audio cadence alone
                # cannot distinguish footsteps from parabolic pings, interactions, or effects.
                if len(intervals) >= 3 and candidate and cv < 0.20:
                    confidence = "Moderate (timing only)"
                elif len(intervals) >= 2 and candidate:
                    confidence = "Low–moderate (timing only)"
                else:
                    confidence = "Low / unclassified"
                self.confidence_var.set(f"Pattern confidence: {confidence}")

                if candidate and len(intervals) >= 2 and now - self.last_cadence_report_time >= 2.0:
                    stamp = time.strftime("%H:%M:%S", time.localtime(now))
                    self.events.appendleft(
                        f"{stamp}  Repeated impact cadence candidate  [{confidence}]"
                    )
                    self.last_cadence_report_time = now

        self.speed_var.set("Movement speed: see the Ghost ID tab (mark a hunt with F8)")

        # Sustained sound has its own cooldown so it cannot suppress impact events.
        if (rms > max(0.012, self.noise_floor * 3.5) and metrics["zcr"] < 0.12
                and now - self.last_sustained_event_time >= EVENT_COOLDOWN):
            stamp = time.strftime("%H:%M:%S", time.localtime(now))
            self.events.appendleft(f"{stamp}  Sustained / low-frequency sound  [low confidence]")
            self.last_sustained_event_time = now

    def update_ui(self):
        try:
            self._update_ui_once()
        except Exception as exc:
            self.status_var.set(f"UI error: {exc}")
        finally:
            self.root.after(UI_REFRESH_MS, self.update_ui)

    def _update_ui_once(self):
        try:
            while True:
                packet = self.audio_queue.get_nowait()
                # packet[0] is a numpy array for normal packets, so only compare
                # to "ERROR" when it is actually a string (array == "ERROR" raises
                # "truth value of an array is ambiguous" and kills the UI loop).
                if isinstance(packet[0], str) and packet[0] == "ERROR":
                    self.status_var.set("Capture error")
                    self.stop_capture()
                    messagebox.showerror("Audio capture failed", packet[1])
                    continue
                wave, metrics, now = packet
                self.last_wave = wave
                self.last_metrics = metrics
                self.classify_pattern(metrics, now)
        except queue.Empty:
            pass

        m = self.last_metrics
        self.rms_var.set(f"RMS: {m['rms']:.4f}")
        self.peak_var.set(f"Peak: {m['peak']:.4f}")
        self.features_var.set(f"Zero crossings: {m['zcr']:.3f}  •  Spectral centroid: {m['centroid']:.0f} Hz")
        self.level["value"] = min(100, m["rms"] * 1200)
        if len(self.events) != self._shown_events or (self.events and self.events[0] != self._shown_top):
            self.event_list.delete(0, tk.END)
            for event in self.events:
                self.event_list.insert(tk.END, event)
            self._shown_events = len(self.events)
            self._shown_top = self.events[0] if self.events else None
        self.draw_wave()
        self._poll_hotkeys()
        self._update_ghost_tab()
        if not self.running and self.capture_thread and not self.stop_event.is_set():
            self.start_button.configure(state="normal")
            self.stop_button.configure(state="disabled")
            self.status_var.set("Stopped")

    # ------------------------------------------------------------------
    # Phase 3: Ghost ID tab
    # ------------------------------------------------------------------
    def _build_ghost_tab(self, parent):
        pad = {"padx": 12, "pady": 5}

        top = ttk.Frame(parent)
        top.pack(fill="x", **pad)
        self.hunt_button = ttk.Button(top, text="Hunt started  (F8)", command=self.toggle_hunt)
        self.hunt_button.pack(side="left")
        ttk.Button(top, text="Clear this hunt  (F9)", command=self.reset_hunt).pack(side="left", padx=8)
        ttk.Button(top, text="New contract", command=self.new_contract).pack(side="left")
        self.hunt_status_var = tk.StringVar(value="No hunt recorded")
        ttk.Label(top, textvariable=self.hunt_status_var).pack(side="right")

        live = ttk.LabelFrame(parent, text="Footstep pace (while a hunt is marked)")
        live.pack(fill="x", **pad)
        self.pace_var = tk.StringVar(value="Mark the hunt start with F8, then stay hidden and listen")
        self.pace_sum_var = tk.StringVar(value="")
        ttk.Label(live, textvariable=self.pace_var, font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=8, pady=(6, 2))
        ttk.Label(live, textvariable=self.pace_sum_var, foreground="#555").pack(anchor="w", padx=8, pady=(0, 2))
        self.hist_var = tk.StringVar(value="")
        ttk.Label(live, textvariable=self.hist_var, foreground="#555").pack(anchor="w", padx=8, pady=(0, 6))

        details = ttk.LabelFrame(parent, text="Hunt details (all optional, more = better)")
        details.pack(fill="x", **pad)
        self.sanity_var = tk.StringVar(value="")
        self.cal_var = tk.StringVar(value=str(int(DEFAULT_CAL_BPM)))
        self.sens_var = tk.DoubleVar(value=3.5)
        ttk.Label(details, text="Team average sanity when the hunt began (%):").grid(row=0, column=0, sticky="w", padx=8, pady=3)
        ttk.Entry(details, textvariable=self.sanity_var, width=6).grid(row=0, column=1, sticky="w", pady=3)
        ttk.Label(details, text="Steps/min of a normal 1.7 m/s ghost (calibration):").grid(row=1, column=0, sticky="w", padx=8, pady=3)
        ttk.Spinbox(details, from_=90, to=140, increment=1, textvariable=self.cal_var, width=6).grid(row=1, column=1, sticky="w", pady=3)
        ttk.Label(details, text="Footstep sensitivity (lower = picks up quieter steps):").grid(row=2, column=0, sticky="w", padx=8, pady=3)
        ttk.Scale(details, from_=2.0, to=6.0, variable=self.sens_var, command=self._on_sensitivity,
                  length=150).grid(row=2, column=1, sticky="w", pady=3)

        ev = ttk.LabelFrame(parent, text="Evidence")
        ev.pack(fill="x", **pad)
        self.found_vars = {}
        self.ruled_vars = {}
        ttk.Label(ev, text="Found:").grid(row=1, column=0, sticky="w", padx=8)
        ttk.Label(ev, text="Ruled out:").grid(row=2, column=0, sticky="w", padx=8, pady=(0, 4))
        for i, name in enumerate(EVIDENCE, start=1):
            ttk.Label(ev, text=EVIDENCE_SHORT.get(name, name)).grid(row=0, column=i, padx=4)
            self.found_vars[name] = tk.BooleanVar(value=False)
            self.ruled_vars[name] = tk.BooleanVar(value=False)
            ttk.Checkbutton(ev, variable=self.found_vars[name]).grid(row=1, column=i)
            ttk.Checkbutton(ev, variable=self.ruled_vars[name]).grid(row=2, column=i, pady=(0, 4))

        res = ttk.LabelFrame(parent, text="Suspects (relative likelihood, not a confirmation)")
        res.pack(fill="both", expand=True, **pad)
        self.result_list = tk.Listbox(res, height=11, font=("Consolas", 10), exportselection=False)
        self.result_list.pack(fill="both", expand=True, padx=8, pady=(8, 4))
        self.result_list.bind("<<ListboxSelect>>", self._on_result_select)
        self.detail_var = tk.StringVar(value="")
        ttk.Label(res, textvariable=self.detail_var, wraplength=650, justify="left", foreground="#555").pack(anchor="w", padx=8, pady=(0, 8))

    def _on_sensitivity(self, _value=None):
        self.onset_ratio = float(self.sens_var.get())

    def _drain_onsets(self):
        try:
            while True:
                self.onset_queue.get_nowait()
        except queue.Empty:
            pass

    def _reset_hunt_state(self):
        """Clear the CURRENT hunt only (past hunts are kept for the aging check)."""
        self.hunting = False
        self.tracker.reset()
        if self._current_in_history and self.hunt_history:
            self.hunt_history.pop()
        self._current_in_history = False
        self._ghost_sig = None
        if hasattr(self, "hunt_button"):
            self.hunt_button.configure(text="Hunt started  (F8)")
            self.hunt_status_var.set("No hunt recorded")

    def toggle_hunt(self, force_end=False):
        if self.hunting or force_end:
            self.hunting = False
            self.hunt_button.configure(text="Hunt started  (F8)")
            summary = self.tracker.summary(self._parse_cal())
            if summary and not self._current_in_history:
                self.hunt_history.append(summary["start"] * self._parse_cal() / STANDARD_SPEED)
                self._current_in_history = True
            self.hunt_status_var.set(f"Hunt #{len(self.hunt_history)} recorded ({self.tracker.steps} steps heard)")
            self._ghost_sig = None
            return
        if not self.running:
            self.hunt_status_var.set("Start capture on the Audio tab first")
            return
        self.tracker.reset()
        self._current_in_history = False
        self.hunting = True
        self._ghost_sig = None
        self.hunt_button.configure(text="Hunt ended  (F8)")
        self.hunt_status_var.set("HUNT — listening for footsteps…")

    def reset_hunt(self):
        self._reset_hunt_state()

    def new_contract(self):
        """Forget every hunt (use between contracts, since Thaye resets each game)."""
        self._reset_hunt_state()
        self.hunt_history.clear()
        self.monitor.reset()
        self._monitor_sig = None

    def _history_speeds(self, cal):
        hist = self.hunt_history[:-1] if self._current_in_history else self.hunt_history
        return [bpm_to_speed(b, cal) for b in hist]

    # ------------------------------------------------------------------
    # Step Monitor tab
    # ------------------------------------------------------------------
    def _build_monitor_tab(self, parent):
        pad = {"padx": 12, "pady": 5}
        top = ttk.Frame(parent)
        top.pack(fill="x", **pad)
        self.rate_var = tk.StringVar(value="— steps/sec")
        ttk.Label(top, textvariable=self.rate_var, font=("Segoe UI", 30, "bold")).pack(anchor="w")
        self.rate_sub_var = tk.StringVar(value="Waiting for footsteps (runs on its own, no F8 needed)")
        ttk.Label(top, textvariable=self.rate_sub_var, foreground="#555").pack(anchor="w")

        row = ttk.Frame(parent)
        row.pack(fill="x", **pad)
        self.speedup_var = tk.StringVar(value="Speedup  ×1.00")
        ttk.Label(row, textvariable=self.speedup_var, font=("Segoe UI", 16, "bold")).pack(side="left")
        self.state_label = ttk.Label(row, text="", font=("Segoe UI", 12, "bold"))
        self.state_label.pack(side="left", padx=14)
        self.mon_detail_var = tk.StringVar(value="")
        ttk.Label(parent, textvariable=self.mon_detail_var, foreground="#555").pack(anchor="w", padx=14)

        chart = ttk.LabelFrame(parent, text="Steps per second — last 40 s")
        chart.pack(fill="both", expand=True, **pad)
        self.mon_canvas = tk.Canvas(chart, height=250, background="#101820", highlightthickness=0)
        self.mon_canvas.pack(fill="both", expand=True, padx=8, pady=8)

        ev = ttk.LabelFrame(parent, text="Speed changes")
        ev.pack(fill="x", **pad)
        self.mon_events = tk.Listbox(ev, height=7, font=("Consolas", 10))
        self.mon_events.pack(fill="x", padx=8, pady=8)

        bottom = ttk.Frame(parent)
        bottom.pack(fill="x", padx=12, pady=(0, 8))
        ttk.Button(bottom, text="Reset monitor", command=self._reset_monitor).pack(side="left")
        ttk.Button(bottom, text="Save step log (CSV)", command=self.save_step_log).pack(side="left", padx=8)
        self.mon_status_var = tk.StringVar(value="")
        ttk.Label(bottom, textvariable=self.mon_status_var, foreground="#555").pack(side="left", padx=8)

    def _reset_monitor(self):
        self.monitor.reset()
        self._monitor_sig = None
        self.mon_status_var.set("")

    def save_step_log(self):
        rows = self.monitor.rows()
        if not rows:
            self.mon_status_var.set("Nothing to save yet")
            return
        folder = Path.home() / "Documents"
        if not folder.exists():
            folder = Path.home()
        path = folder / f"phasmo_step_log_{time.strftime('%Y%m%d_%H%M%S')}.csv"
        cal = self._parse_cal()
        try:
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["stream_time_s", "interval_s", "steps_per_sec", "speed_m_s", "speedup_ratio"])
                for t, iv, rate, ratio in rows:
                    w.writerow([f"{t:.3f}", f"{iv:.3f}", f"{rate:.3f}", f"{bpm_to_speed(rate * 60, cal):.3f}", f"{ratio:.3f}"])
            self.mon_status_var.set(f"Saved: {path}")
        except OSError as exc:
            self.mon_status_var.set(f"Could not save: {exc}")

    def _update_monitor_tab(self, cal):
        mon = self.monitor
        silent = time.time() - self._last_onset_wall if self._last_onset_wall else None
        if mon.rate is None:
            self.rate_var.set("— steps/sec")
            if mon.steps:
                self.rate_sub_var.set(f"{mon.steps} step(s) heard — need a few more in a row")
            return
        live = silent is not None and silent < mon.GAP_RESET
        sps = mon.rate
        shown = f"{sps:.2f} steps/sec" if live else f"{sps:.2f} steps/sec  (last)"
        self.rate_var.set(shown)
        self.rate_sub_var.set(f"{sps * 60:.0f} steps/min   ≈   {bpm_to_speed(sps * 60, cal):.2f} m/s   "
                              f"•   steps in this run: {mon.run_steps}")
        if mon.baseline is not None:
            self.speedup_var.set(f"Speedup  ×{mon.ratio:.2f}")
            st = mon.state()
            colour = {"steady": "#2e7d32", "speeding up": "#d35400", "slowing down": "#1f6fb2"}.get(st, "#c0392b")
            self.state_label.configure(text=st, foreground=colour)
            self.mon_detail_var.set(
                f"Run start {mon.baseline:.2f} steps/s ({bpm_to_speed(mon.baseline * 60, cal):.2f} m/s)   •   "
                f"highest speedup this run ×{mon.run_peak:.2f}   •   "
                f"×1.65 = normal line-of-sight maximum")
        sig = (mon.steps, round(cal), live)
        if sig == self._monitor_sig:
            return
        self._monitor_sig = sig
        self.mon_events.delete(0, tk.END)
        for t, text in reversed(mon.events[-40:]):
            self.mon_events.insert(tk.END, f"{int(t // 60):02d}:{t % 60:04.1f}   {text}")
        self._draw_monitor_chart()

    def _draw_monitor_chart(self):
        c = self.mon_canvas
        c.delete("all")
        w = max(50, c.winfo_width())
        h = max(50, c.winfo_height())
        left, right, top, bottom = 38, 10, 10, 20
        pw, ph = w - left - right, h - top - bottom
        pts = self.monitor.points
        window = 40.0
        t_end = pts[-1][0] if pts else window
        t_start = t_end - window
        vis = [(t, r) for t, r in pts if t >= t_start]
        ymax = max(4.0, (max(r for _, r in vis) * 1.15) if vis else 4.0)

        def X(t):
            return left + (t - t_start) / window * pw

        def Y(v):
            return top + ph - (v / ymax) * ph

        for v in range(0, int(ymax) + 1):
            y = Y(v)
            c.create_line(left, y, w - right, y, fill="#223040")
            c.create_text(left - 6, y, text=str(v), fill="#9fb3c8", anchor="e", font=("Segoe UI", 8))
        c.create_text(left, h - 8, text="-40 s", fill="#9fb3c8", anchor="w", font=("Segoe UI", 8))
        c.create_text(w - right, h - 8, text="now", fill="#9fb3c8", anchor="e", font=("Segoe UI", 8))
        base = self.monitor.baseline
        if base:
            c.create_line(left, Y(base), w - right, Y(base), fill="#4c8dff", dash=(4, 3))
            c.create_text(left + 4, Y(base) - 7, text="run start", fill="#4c8dff", anchor="w", font=("Segoe UI", 8))
            cap = base * self.monitor.LOS_MAX
            if cap <= ymax:
                c.create_line(left, Y(cap), w - right, Y(cap), fill="#e5534b", dash=(4, 3))
                c.create_text(left + 4, Y(cap) - 7, text="×1.65 line-of-sight cap", fill="#e5534b",
                              anchor="w", font=("Segoe UI", 8))
        if len(vis) >= 2:
            coords = []
            for t, r in vis:
                coords.extend((X(t), Y(r)))
            c.create_line(*coords, fill="#62d6a8", width=2)
            for t, r in vis:
                c.create_oval(X(t) - 2, Y(r) - 2, X(t) + 2, Y(r) + 2, fill="#62d6a8", outline="")

    def _poll_hotkeys(self):
        """Global F8/F9 so you never have to alt-tab out of the game (Windows only)."""
        if sys.platform != "win32":
            return
        try:
            import ctypes
            user32 = ctypes.windll.user32
            for key, handler in ((HOTKEY_HUNT, self.toggle_hunt), (HOTKEY_RESET, self.reset_hunt)):
                down = bool(user32.GetAsyncKeyState(key) & 0x8000)
                if down and not self._key_state.get(key, False):
                    handler()
                self._key_state[key] = down
        except Exception:
            pass

    def _parse_sanity(self):
        text = self.sanity_var.get().strip().rstrip("%").strip()
        if not text:
            return None
        try:
            return max(0.0, min(100.0, float(text)))
        except ValueError:
            return None

    def _parse_cal(self):
        try:
            return max(80.0, min(160.0, float(self.cal_var.get())))
        except ValueError:
            return DEFAULT_CAL_BPM

    def _update_ghost_tab(self):
        # Footstep onsets only count while a hunt is marked; otherwise they are discarded.
        try:
            while True:
                t = self.onset_queue.get_nowait()
                self.monitor.add(t)
                self._last_onset_wall = time.time()
                if self.hunting:
                    self.tracker.add(t)
        except queue.Empty:
            pass

        cal = self._parse_cal()
        self._update_monitor_tab(cal)
        if self.hunting or self.tracker.steps:
            latest = self.tracker.latest(cal)
            if latest:
                bpm, speed = latest
                quiet = self.hunting and (time.time() - self._last_onset_wall) > 2.0
                tail = "   (no steps for 2 s)" if quiet else ""
                self.pace_var.set(f"Steps heard: {self.tracker.steps}   •   Pace: {bpm:.0f} steps/min  ≈  {speed:.2f} m/s{tail}")
            else:
                self.pace_var.set(f"Steps heard: {self.tracker.steps}   •   waiting for ~8 steady footsteps…")
        summary = self.tracker.summary(cal)
        if summary:
            self.pace_sum_var.set(
                f"Start {summary['start']:.2f}   •   median {summary['median']:.2f}   •   "
                f"min {summary['min']:.2f}   •   max {summary['max']:.2f} m/s   ({summary['n']} readings)")
        else:
            self.pace_sum_var.set("")

        sanity = self._parse_sanity()
        found = tuple(n for n, v in self.found_vars.items() if v.get())
        ruled = tuple(n for n, v in self.ruled_vars.items() if v.get())
        history = self._history_speeds(cal)
        past = [bpm_to_speed(b, cal) for b in self.hunt_history]
        self.hist_var.set("Hunts this contract (start m/s): " + "  →  ".join(f"{v:.2f}" for v in past) if past else "")
        sig = (len(self.tracker.readings), sanity, found, ruled, cal, tuple(round(h, 2) for h in history), self._current_in_history)
        if sig == self._ghost_sig:
            return
        self._ghost_sig = sig

        results = rank_ghosts(summary, sanity, found, ruled, history)
        self._results = results
        self.result_list.delete(0, tk.END)
        if not summary and sanity is None and not found and not ruled:
            self.result_list.insert(tk.END, "Nothing to go on yet.")
            self.result_list.insert(tk.END, "• Press F8 when a hunt starts and F8 again when it ends")
            self.result_list.insert(tk.END, "• Optionally enter your sanity at hunt start and any evidence")
            self.detail_var.set("")
            return
        if not results:
            self.result_list.insert(tk.END, "No ghost matches these evidence choices — check the boxes.")
            self.detail_var.set("")
            return
        for i, r in enumerate(results[:10], start=1):
            self.result_list.insert(tk.END, f"{i:>2}. {r['name']:<12}{r['share']:5.1f}%   {', '.join(r['reasons'])}")
        if len(results) > 10:
            self.result_list.insert(tk.END, f"    …and {len(results) - 10} more, all less likely")
        self.result_list.selection_set(0)
        self._on_result_select()
        if summary is None and self.tracker.steps:
            self.detail_var.set("Not enough steady footsteps yet for a speed estimate (need ~10).")

    def _on_result_select(self, _event=None):
        sel = self.result_list.curselection()
        if not sel or sel[0] >= len(self._results):
            return
        r = self._results[sel[0]]
        self.detail_var.set(f"{r['name']}: {' • '.join(r['evidence'])}" + (f"   —   {r['note']}" if r['note'] else ""))

    def draw_wave(self):
        c = self.wave_canvas
        c.delete("all")
        w = max(1, c.winfo_width())
        h = max(1, c.winfo_height())
        mid = h // 2
        c.create_line(0, mid, w, mid, fill="#34495e")
        samples = self.last_wave
        if len(samples) < 2:
            return
        points = []
        for i, value in enumerate(samples):
            x = int(i * (w - 1) / (len(samples) - 1))
            y = int(mid - float(value) * mid * 3.0)
            points.extend((x, max(0, min(h, y))))
        if len(points) >= 4:
            c.create_line(*points, fill="#62d6a8", width=1)

    def close(self):
        self.stop_event.set()
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    AudioApp(root)
    root.mainloop()
