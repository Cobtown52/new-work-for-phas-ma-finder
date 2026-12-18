PHASMO AUTO-ID — PHASE 2

This version adds experimental audio-pattern detection and a recent-event list.
It also uses a short audio queue and 100 ms UI refresh to reduce visible lag.

IMPORTANT LIMITATIONS
- This detects generic signal patterns only.
- "Impact-like transient" is NOT confirmed footsteps.
- "Repeated pulse pattern" is NOT confirmed ghost footsteps.
- "Sustained / low-frequency sound" is NOT confirmed ghost speech or a hunt.
- It does not identify ghosts or automatically eliminate candidates.
- The event labels have low confidence and may be triggered by ordinary game sounds.

PRIVACY
Audio is processed in memory on your PC. It is not saved or uploaded by this program.

BUILD
Upload these files to the root of your GitHub repository, replacing the existing
phasmo_autoid.py and requirements.txt, and adding/replacing:
.github/workflows/build-windows.yml

Then use GitHub Actions to run "Build Phasmo Auto-ID Windows EXE" and download
the artifact "PhasmoAutoID-Phase2-Windows-EXE".

No local Python installation is required. Do not run run.bat or install Python
on your PC for this GitHub build workflow.
