# Phasmo Auto-ID — Phase 3

Standalone Windows audio analysis companion for Phasmophobia.

## Phase 3 features
- Windows loopback audio capture from the selected playback device.
- Live RMS/peak, zero-crossing, spectral-centroid and waveform display.
- Experimental transient onset tracking.
- Repeated-event cadence (events per minute), mean interval, and timing-variation estimate.
- No audio recording, upload, game-file modification, or game-memory access.

## Important limitations
These are generic audio-signal measurements. An impact-like onset is not proof of a footstep. A repeated cadence is not proof of ghost movement. Audio alone does not reliably establish a hunt, identify a ghost, or provide movement speed in game units. Do not eliminate ghosts based on these experimental labels.

## Build
Push this repository to GitHub. The GitHub Actions workflow builds the Windows executable. Download the artifact from the completed Actions run.
