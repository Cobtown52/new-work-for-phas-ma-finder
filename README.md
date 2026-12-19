# Phasmo Auto-ID — Phase 3.2

## What this version does
- Everything from Phase 3.1 (Audio tab): loopback capture, live signal, impact cadence analysis.
- NEW "Ghost ID" tab: measures ghost footstep pace during a hunt, converts it to an estimated
  speed (m/s), and ranks all 30 ghosts using reference data (speed, hunt-sanity threshold, evidence).

## How to use it in a game
1. Audio tab: choose your playback device, press Start capture.
2. When a hunt starts, press F8 (works while Phasmophobia has focus). Hide and stay still.
3. When the hunt ends, press F8 again. F9 clears the hunt.
4. Optional but helpful: type your team's average sanity at hunt start, and tick any evidence found
   or ruled out. Each narrows the list.
5. Read the Suspects list. Click a ghost to see its evidence and tell.

## Limits (please read)
- Speed only separates ghosts that move differently. A normal 1.7 m/s ghost matches ~16 ghosts.
  Revenant/Deogen/Thaye/Deildegast (slow or fast), Twins, Jinn/Raiju (fast), Hantu etc. narrow well.
- Player footsteps, Parabolic Microphone pings and game effects can look like ghost steps.
- Footstep rate -> speed uses a calibration (default 115 steps/min = 1.7 m/s). Sources vary between
  ~115 and ~120. If a known normal ghost reads off, adjust the calibration box.
- Results are relative likelihoods, not a confirmation. No audio is saved or uploaded.

## Files
- phasmo_autoid.py  app + UI
- ghost_logic.py    footstep timing, cadence -> speed, ranking
- ghost_data.py     reference sheet data for all 30 ghosts (edit here when the game updates)
- ghosts.json       old evidence-only list from Phase 1 (no longer used)

## Build on GitHub
1. Upload ALL files above (keep .github/workflows/build-windows.yml in that folder).
2. Actions tab -> "Build Phasmo Auto-ID Windows EXE" -> Run workflow.
3. Download artifact PhasmoAutoID-Phase3.2-Windows-EXE.
