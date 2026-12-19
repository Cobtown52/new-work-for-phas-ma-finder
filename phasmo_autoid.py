import queue
import threading
import time
from collections import deque
import tkinter as tk
from tkinter import ttk, messagebox

import numpy as np
import soundcard as sc

APP_TITLE = "Phasmo Auto-ID — Phase 3"
SAMPLE_RATE = 48000
CHUNK_SECONDS = 0.10
UI_REFRESH_MS = 100
EVENT_COOLDOWN = 0.65

class AudioApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("700x760")
        self.root.minsize(600, 650)
        self.root.attributes("-topmost", True)

        self.audio_queue = queue.Queue(maxsize=5)
        self.stop_event = threading.Event()
        self.capture_thread = None
        self.running = False
        self.last_event_time = 0.0
        self.energy_history = deque(maxlen=30)
        self.event_times = deque(maxlen=20)
        self.was_above_burst = False
        self.last_cadence_text = "Cadence: waiting for repeated events"
        self.noise_floor = 0.002
        self.last_wave = np.zeros(240, dtype=np.float32)
        self.last_metrics = {"rms": 0.0, "peak": 0.0, "zcr": 0.0, "centroid": 0.0}
        self.events = deque(maxlen=100)
        self._shown_events = -1
        self._shown_top = None

        self._build_ui()
        self.refresh_devices()
        self.root.after(UI_REFRESH_MS, self.update_ui)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def _build_ui(self):
        pad = {"padx": 12, "pady": 5}
        ttk.Label(self.root, text="PHASMO AUTO-ID", font=("Segoe UI", 17, "bold")).pack(pady=(12, 0))
        ttk.Label(self.root, text="Phase 3 • Audio behavior analysis (experimental)", foreground="#666").pack(pady=(0, 10))

        device_frame = ttk.LabelFrame(self.root, text="Audio input")
        device_frame.pack(fill="x", **pad)
        self.device_var = tk.StringVar()
        self.device_box = ttk.Combobox(device_frame, textvariable=self.device_var, state="readonly")
        self.device_box.pack(side="left", fill="x", expand=True, padx=8, pady=8)
        ttk.Button(device_frame, text="Refresh", command=self.refresh_devices).pack(side="left", padx=8)

        controls = ttk.Frame(self.root)
        controls.pack(fill="x", **pad)
        self.start_button = ttk.Button(controls, text="Start capture", command=self.start_capture)
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(controls, text="Stop", command=self.stop_capture, state="disabled")
        self.stop_button.pack(side="left", padx=8)
        self.status_var = tk.StringVar(value="Stopped")
        ttk.Label(controls, textvariable=self.status_var).pack(side="right")

        meter = ttk.LabelFrame(self.root, text="Live signal")
        meter.pack(fill="x", **pad)
        self.rms_var = tk.StringVar(value="RMS: 0.0000")
        self.peak_var = tk.StringVar(value="Peak: 0.0000")
        self.features_var = tk.StringVar(value="Zero crossings: 0.00  •  Spectral centroid: 0 Hz")
        ttk.Label(meter, textvariable=self.rms_var).pack(anchor="w", padx=8, pady=(5, 0))
        self.level = ttk.Progressbar(meter, maximum=100, mode="determinate")
        self.level.pack(fill="x", padx=8, pady=5)
        ttk.Label(meter, textvariable=self.peak_var).pack(anchor="w", padx=8)
        ttk.Label(meter, textvariable=self.features_var, foreground="#555").pack(anchor="w", padx=8, pady=(0, 6))

        behavior = ttk.LabelFrame(self.root, text="Repeated-event analysis")
        behavior.pack(fill="x", **pad)
        self.cadence_var = tk.StringVar(value="Cadence: waiting for repeated events")
        self.regularity_var = tk.StringVar(value="Timing consistency: not enough events")
        self.speed_var = tk.StringVar(value="Movement speed: not estimated from audio")
        ttk.Label(behavior, textvariable=self.cadence_var).pack(anchor="w", padx=8, pady=(6, 2))
        ttk.Label(behavior, textvariable=self.regularity_var).pack(anchor="w", padx=8, pady=2)
        ttk.Label(behavior, textvariable=self.speed_var, foreground="#555").pack(anchor="w", padx=8, pady=(2, 6))

        event_frame = ttk.LabelFrame(self.root, text="Detected audio patterns")
        event_frame.pack(fill="both", expand=True, **pad)
        self.event_list = tk.Listbox(event_frame, height=10, font=("Consolas", 10))
        self.event_list.pack(fill="both", expand=True, padx=8, pady=8)

        timeline_frame = ttk.LabelFrame(self.root, text="Recent audio activity")
        timeline_frame.pack(fill="x", **pad)
        self.wave_canvas = tk.Canvas(timeline_frame, height=75, background="#101820", highlightthickness=0)
        self.wave_canvas.pack(fill="x", padx=8, pady=8)

        ttk.Label(
            self.root,
            text=("Experimental audio analysis only. Repeated impacts are described as footstep-like cadence, not confirmed footsteps. "
                  "This version does not confirm hunts, identify ghosts, or calculate movement speed. No audio is saved or uploaded."),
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
        self.running = True
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.status_var.set("Listening")
        self.capture_thread = threading.Thread(target=self.capture_loop, args=(device,), daemon=True)
        self.capture_thread.start()

    def stop_capture(self):
        self.stop_event.set()
        self.running = False
        self.start_button.configure(state="normal")
        self.stop_button.configure(state="disabled")
        self.status_var.set("Stopped")

    def capture_loop(self, device):
        frames = int(SAMPLE_RATE * CHUNK_SECONDS)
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
        """Track transient onsets and cadence; labels are deliberately non-definitive."""
        rms = metrics["rms"]
        self.energy_history.append(rms)
        if len(self.energy_history) < 8:
            return

        recent = list(self.energy_history)
        baseline = max(0.0015, float(np.percentile(recent, 35)))
        self.noise_floor = 0.95 * self.noise_floor + 0.05 * baseline
        threshold = max(0.008, self.noise_floor * 2.8)
        above = rms > threshold and metrics["peak"] > max(0.025, threshold * 1.8)

        # Record only the rising edge of a burst, not every 100 ms chunk it spans.
        if above and not self.was_above_burst and now - self.last_event_time > 0.18:
            self.event_times.append(now)
            self.last_event_time = now
            stamp = time.strftime("%H:%M:%S", time.localtime(now))
            self.events.appendleft(f"{stamp}  Impact-like audio onset  [experimental]")
        self.was_above_burst = above

        while self.event_times and now - self.event_times[0] > 8.0:
            self.event_times.popleft()

        if len(self.event_times) >= 3:
            times = np.asarray(self.event_times, dtype=float)
            intervals = np.diff(times)
            # Ignore implausibly close onsets that are likely one sound split across chunks.
            intervals = intervals[(intervals >= 0.20) & (intervals <= 4.0)]
            if len(intervals) >= 2:
                mean_interval = float(np.mean(intervals))
                cv = float(np.std(intervals) / mean_interval) if mean_interval > 0 else 1.0
                cadence = 60.0 / mean_interval if mean_interval > 0 else 0.0
                self.cadence_var.set(f"Cadence: {cadence:.1f} events/min  •  Mean gap: {mean_interval:.2f} s")
                if cv < 0.20:
                    consistency = "Fairly regular"
                    label = "Regular repeated-event cadence"
                elif cv < 0.45:
                    consistency = "Somewhat variable"
                    label = "Variable repeated-event cadence"
                else:
                    consistency = "Irregular"
                    label = "Irregular repeated-event cadence"
                self.regularity_var.set(f"Timing consistency: {consistency}  (variation {cv:.2f})")
                # Do not present cadence as in-game movement speed.
                self.speed_var.set("Movement speed: not estimated — audio cadence is not distance or m/s")
                if above and now - self.last_event_time > EVENT_COOLDOWN:
                    stamp = time.strftime("%H:%M:%S", time.localtime(now))
                    self.events.appendleft(f"{stamp}  {label}  [low confidence]")
            else:
                self.cadence_var.set("Cadence: collecting more separated events")
        elif len(self.event_times) > 0:
            self.cadence_var.set(f"Cadence: {len(self.event_times)} event(s) detected; need more to measure")
            self.regularity_var.set("Timing consistency: not enough events")
        else:
            self.cadence_var.set("Cadence: waiting for repeated events")
            self.regularity_var.set("Timing consistency: not enough events")

        if rms > max(0.012, self.noise_floor * 3.5) and metrics["zcr"] < 0.12:
            if now - self.last_event_time > EVENT_COOLDOWN:
                stamp = time.strftime("%H:%M:%S", time.localtime(now))
                self.events.appendleft(f"{stamp}  Sustained / low-frequency sound  [low confidence]")
                self.last_event_time = now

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
        if not self.running and self.capture_thread and not self.stop_event.is_set():
            self.start_button.configure(state="normal")
            self.stop_button.configure(state="disabled")
            self.status_var.set("Stopped")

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
