PHASMO AUTO-ID — PHASE 1 AUDIO CAPTURE (Windows 11)

This build adds a local Windows playback-audio monitor for your headphones.
It captures the selected output device using Windows WASAPI loopback via the
SoundCard Python package. Audio chunks are analyzed in memory; no recordings
are written to disk and no audio is uploaded.

WHAT IT DOES
- Lists Windows playback loopback devices (choose your headphone output).
- Starts/stops capture.
- Shows live RMS/peak level and a recent waveform.
- Reports a rough zero-crossing frequency estimate for signal diagnostics.

WHAT IT DOES NOT DO YET
- It does not classify footsteps, identify ghost sounds, measure ghost movement
  speed, detect hunts, infer sanity, or eliminate ghosts from behavior.
- The zero-crossing estimate is not a ghost-speed measurement.
- This is the capture/diagnostics foundation for later recognition work.

RUN LOCALLY
1. Install Python 3.10+ (Python 3.12 recommended).
2. Extract this folder.
3. Double-click run.bat. It installs the listed packages and opens the monitor.
4. Select your headphone playback device and click Start audio monitor.
5. Play a video or game sound to verify the meter and waveform move.

BUILD WINDOWS EXE USING GITHUB ACTIONS
1. Upload the CONTENTS of this folder to your repository root, including .github.
2. Open Actions.
3. Select "Build Phasmo Auto-ID Windows EXE".
4. Click Run workflow.
5. Download artifact "PhasmoAutoID-Phase1-Windows-EXE".
6. Extract and run PhasmoAutoID.exe.

TROUBLESHOOTING
- If no loopback devices appear, confirm your headphones are the active Windows
  output device, then click Refresh.
- If capture fails, restart the app and select another loopback entry for the
  same headphone output.
- Some Bluetooth/headset driver configurations expose multiple output devices.
  Choose the one that actually plays Windows audio.

PRIVACY
- Processing is local.
- The application does not save audio to files or transmit it.
- Closing the application stops capture.

The ghost evidence list included in this package is a starter reference and is
not used by the Phase 1 audio monitor.
