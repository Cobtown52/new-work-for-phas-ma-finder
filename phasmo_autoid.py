import tkinter as tk
from tkinter import ttk, messagebox
from pathlib import Path
import threading, queue, time, math, json, sys

APP_TITLE = "Phasmo Auto-ID — Phase 1 Audio Monitor"
SAMPLE_RATE = 48000
CHUNK_SECONDS = 0.20

def resource_path(name):
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return root / name

class AudioWorker(threading.Thread):
    """Captures the selected Windows playback device through WASAPI loopback."""
    def __init__(self, device_name, output_queue, stop_event):
        super().__init__(daemon=True)
        self.device_name = device_name
        self.output_queue = output_queue
        self.stop_event = stop_event

    def run(self):
        try:
            import soundcard as sc
            # Loopback microphones are the Windows equivalent of recording what
            # is playing through a selected output device.
            devices = sc.all_microphones(include_loopback=True)
            device = next((m for m in devices
                           if getattr(m, "isloopback", False) and m.name == self.device_name), None)
            if device is None:
                # Device names may be represented slightly differently by the backend.
                device = next((m for m in devices
                               if getattr(m, "isloopback", False)
                               and self.device_name.lower() in m.name.lower()), None)
            if device is None:
                raise RuntimeError("Could not find the selected playback loopback device. "
                                   "Try refreshing devices or selecting another output.")
            with device.recorder(samplerate=SAMPLE_RATE, channels=2) as recorder:
                while not self.stop_event.is_set():
                    data = recorder.record(numframes=int(SAMPLE_RATE * CHUNK_SECONDS))
                    if data is None or len(data) == 0:
                        continue
                    # Only send compact measurements and a small waveform sample to the UI.
                    mono = data.mean(axis=1) if getattr(data, "ndim", 1) > 1 else data
                    rms = float((sum(float(x)*float(x) for x in mono) / len(mono)) ** 0.5)
                    peak = float(max(abs(float(x)) for x in mono))
                    stride = max(1, len(mono)//160)
                    wave = [float(x) for x in mono[::stride][:160]]
                    # Approximate dominant frequency using a lightweight zero-crossing estimate.
                    crossings = 0
                    for i in range(1, len(mono)):
                        if (mono[i-1] <= 0 < mono[i]) or (mono[i-1] >= 0 > mono[i]):
                            crossings += 1
                    zcr_hz = crossings / (2.0 * CHUNK_SECONDS)
                    self.output_queue.put(("audio", rms, peak, zcr_hz, wave, time.time()))
        except Exception as exc:
            self.output_queue.put(("error", str(exc)))

class App:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("500x570")
        self.root.minsize(440, 500)
        self.root.attributes("-topmost", True)
        self.root.configure(bg="#11151b")
        self.events = queue.Queue()
        self.stop_event = threading.Event()
        self.worker = None
        self.running = False
        self.last_wave = []
        self.rms = 0.0
        self.peak = 0.0
        self.build()
        self.refresh_devices()
        self.root.after(100, self.poll)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def build(self):
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TFrame", background="#11151b")
        style.configure("TLabel", background="#11151b", foreground="#e8edf2")
        style.configure("TButton", padding=6)
        style.configure("Title.TLabel", font=("Segoe UI", 15, "bold"), foreground="#ffffff")
        style.configure("Muted.TLabel", foreground="#aab4c0", font=("Segoe UI", 9))
        outer = ttk.Frame(self.root, padding=12); outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="PHASMO AUTO-ID", style="Title.TLabel").pack(anchor="w")
        ttk.Label(outer, text="PHASE 1  /  LOCAL WINDOWS AUDIO CAPTURE", style="Muted.TLabel").pack(anchor="w", pady=(1,10))

        panel = tk.Frame(outer, bg="#1b2530", padx=10, pady=9); panel.pack(fill="x")
        tk.Label(panel, text="PLAYBACK DEVICE (YOUR HEADPHONES)", bg="#1b2530",
                 fg="#dce5ed", font=("Segoe UI",9,"bold")).pack(anchor="w")
        line = tk.Frame(panel, bg="#1b2530"); line.pack(fill="x", pady=(5,0))
        self.device_var = tk.StringVar()
        self.device_box = ttk.Combobox(line, textvariable=self.device_var, state="readonly")
        self.device_box.pack(side="left", fill="x", expand=True)
        ttk.Button(line, text="Refresh", command=self.refresh_devices).pack(side="left", padx=(6,0))

        controls = ttk.Frame(outer); controls.pack(fill="x", pady=10)
        self.start_btn = ttk.Button(controls, text="Start audio monitor", command=self.start)
        self.start_btn.pack(side="left")
        self.stop_btn = ttk.Button(controls, text="Stop", command=self.stop, state="disabled")
        self.stop_btn.pack(side="left", padx=6)
        self.status = tk.Label(outer, text="● STOPPED", bg="#11151b", fg="#f0bd68",
                               font=("Segoe UI",10,"bold"))
        self.status.pack(anchor="w", pady=(0,6))

        meter = tk.Frame(outer, bg="#1b2530", padx=10, pady=10); meter.pack(fill="x")
        tk.Label(meter, text="LIVE AUDIO LEVEL", bg="#1b2530", fg="#dce5ed",
                 font=("Segoe UI",9,"bold")).pack(anchor="w")
        self.level_canvas = tk.Canvas(meter, height=24, bg="#0d1117", highlightthickness=0)
        self.level_canvas.pack(fill="x", pady=(6,3))
        self.level_text = tk.Label(meter, text="RMS: --    Peak: --", bg="#1b2530",
                                   fg="#c3ccd6", font=("Consolas",9))
        self.level_text.pack(anchor="w")

        wavebox = tk.Frame(outer, bg="#1b2530", padx=10, pady=10); wavebox.pack(fill="both", expand=True, pady=(10,0))
        tk.Label(wavebox, text="RECENT WAVEFORM", bg="#1b2530", fg="#dce5ed",
                 font=("Segoe UI",9,"bold")).pack(anchor="w")
        self.wave_canvas = tk.Canvas(wavebox, height=125, bg="#0d1117", highlightthickness=0)
        self.wave_canvas.pack(fill="x", pady=(6,3))
        self.analysis = tk.Label(wavebox, text="No audio data yet.", bg="#1b2530",
                                 fg="#c3ccd6", justify="left", font=("Segoe UI",9))
        self.analysis.pack(anchor="w", pady=(4,0))

        note = ("Local-only prototype. Audio is analyzed in memory and is not saved or uploaded. "
                "This phase measures signal activity; it does NOT yet identify ghost sounds or speed.")
        ttk.Label(outer, text=note, style="Muted.TLabel", wraplength=460).pack(anchor="w", pady=(10,0))

    def refresh_devices(self):
        try:
            import soundcard as sc
            devices = sc.all_microphones(include_loopback=True)
            loopbacks = [m for m in devices if getattr(m, "isloopback", False)]
            names = list(dict.fromkeys(m.name for m in loopbacks))
            self.device_box["values"] = names
            if names:
                self.device_box.current(0)
                self.status.configure(text=f"● READY — found {len(names)} playback loopback device(s)", fg="#8dd7a7")
            else:
                self.status.configure(text="● NO LOOPBACK DEVICES FOUND", fg="#ff9b9b")
                messagebox.showwarning("No playback capture devices",
                    "Windows did not expose a loopback device. Check that your headphones are connected "
                    "and enabled as the Windows output device.")
        except Exception as exc:
            messagebox.showerror("Audio backend error", str(exc))

    def start(self):
        if self.running: return
        name = self.device_var.get()
        if not name:
            messagebox.showwarning("Choose a device", "Select your headphone playback device first.")
            return
        self.stop_event.clear()
        self.worker = AudioWorker(name, self.events, self.stop_event)
        self.worker.start()
        self.running = True
        self.start_btn.configure(state="disabled"); self.stop_btn.configure(state="normal")
        self.status.configure(text="● CONNECTING TO WINDOWS AUDIO…", fg="#8dd7a7")

    def stop(self):
        self.stop_event.set()
        self.running = False
        self.start_btn.configure(state="normal"); self.stop_btn.configure(state="disabled")
        self.status.configure(text="● STOPPED", fg="#f0bd68")

    def poll(self):
        try:
            while True:
                item = self.events.get_nowait()
                if item[0] == "error":
                    self.stop()
                    messagebox.showerror("Audio capture failed", item[1])
                else:
                    _, rms, peak, zcr, wave, stamp = item
                    self.rms, self.peak, self.last_wave = rms, peak, wave
                    self.status.configure(text="● CAPTURING WINDOWS PLAYBACK AUDIO", fg="#8dd7a7")
                    self.level_text.configure(text=f"RMS: {rms:.4f}    Peak: {peak:.4f}    Zero-crossing estimate: {zcr:.0f} Hz")
                    self.draw_meters()
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def draw_meters(self):
        c = self.level_canvas; c.delete("all")
        w = max(c.winfo_width(), 100); h = 24
        level = min(1.0, self.rms * 5.0)
        c.create_rectangle(0, 0, w, h, fill="#0d1117", outline="")
        c.create_rectangle(0, 0, int(w*level), h, fill="#38b978", outline="")
        c.create_text(7, 12, anchor="w", text=f"{level*100:.1f}%", fill="#ffffff", font=("Consolas",9))
        wc = self.wave_canvas; wc.delete("all")
        ww = max(wc.winfo_width(), 100); hh = max(wc.winfo_height(), 60)
        wc.create_line(0, hh/2, ww, hh/2, fill="#394654")
        if len(self.last_wave) > 1:
            pts=[]
            for i,v in enumerate(self.last_wave):
                x=i*ww/(len(self.last_wave)-1); y=hh/2 - max(-1,min(1,v))*hh*0.42
                pts.extend((x,y))
            wc.create_line(*pts, fill="#67c7ff", width=1.5, smooth=False)

    def close(self):
        self.stop()
        self.root.destroy()

if __name__ == "__main__":
    root=tk.Tk()
    App(root)
    root.mainloop()
