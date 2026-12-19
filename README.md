# Phasmo Auto-ID — Phase 3.1

## What this version does
- Captures Windows playback audio through a loopback device.
- Displays live RMS, peak, zero-crossing, spectral-centroid, and waveform information.
- Detects impact-like audio onsets and measures the time between repeated onsets.
- Reports cadence, median gap, timing variation, and a deliberately limited confidence label.
- Keeps sustained/low-frequency sound alerts on a separate cooldown.

## Important limitations
These are experimental audio patterns, not confirmed footsteps. Parabolic Microphone pings, equipment interactions, environmental sounds, and game effects can resemble impact-like onsets. Confidence is capped at moderate because audio timing alone cannot identify the source. This build does not confirm hunts, identify ghosts, or estimate in-game movement speed.

No audio is saved or uploaded. The app does not modify Phasmophobia or its files.

## Build on GitHub
1. Upload/commit the project files to your repository, including `.github/workflows/build-windows.yml`.
2. Open the repository's **Actions** tab.
3. Select **Build Phasmo Auto-ID Windows EXE** and choose **Run workflow**.
4. Download the artifact `PhasmoAutoID-Phase3.1-Windows-EXE` after the run succeeds.

Dependencies are installed by GitHub Actions; Python does not need to be installed on your PC.
