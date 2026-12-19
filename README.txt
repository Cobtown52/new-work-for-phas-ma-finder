# Phasmo Auto-ID — Phase 3.3

## Tabs
- Audio: loopback capture, live signal, impact cadence (unchanged from 3.1).
- Step Monitor (NEW): always-on footstep monitor. Shows steps/sec, steps/min, estimated m/s,
  the speedup versus how the walk started (x1.00 = same speed), a 40 s chart with the
  x1.65 line-of-sight cap, and a log of speed changes (speeding up, at cap, slowed down,
  sudden jump). No F8 needed. A pause of 2 s starts a new run with a new baseline.
  "Save step log (CSV)" writes every step to your Documents folder.
- Ghost ID: F8 = hunt start/end. Ranks the 30 ghosts from footstep speed, hunt sanity and evidence.
  NEW: Thaye checks (its speed and hunt-sanity limit fall together as it ages, and later hunts are
  slower), using the hunts you record this contract. Use "New contract" between games.

## Reading the Step Monitor
- Gradual climb to about x1.65: normal line-of-sight acceleration.
- Instant jump to ~x3: Revenant-style. Slides with distance or object use: Deogen / Deildegast.
- Falls back to x1.00 when the ghost loses sight of you.
- Footstep pace uses a calibration (default 115 steps/min = 1.7 m/s). Adjust it on the Ghost ID tab.

## Limits
- Speed only narrows the list; about 16 ghosts walk at 1.7 m/s.
- Player footsteps, Parabolic Microphone pings and game effects can look like ghost steps.
- Results are relative likelihoods, not a confirmation. No audio is saved or uploaded.

## Build on GitHub
Upload every file (keep .github/workflows/build-windows.yml in that folder), run the
"Build Phasmo Auto-ID Windows EXE" workflow, download PhasmoAutoID-Phase3.3-Windows-EXE.
