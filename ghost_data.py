"""
Reference data for all 30 Phasmophobia ghosts (Phase 3).

Compiled from community reference sheets (Steam guides, phasmocheatsheet.wiki,
davoltamedia, gamerant, blueprintedgaming, games-trainer) as of Dec 2026.
Sources occasionally disagree; where they do, the value used is noted below.

Fields
  evidence    the 3 evidence types (The Mimic also shows fake Ghost Orbs)
  hunt_max    highest average-sanity % at which the ghost can normally start a hunt
  any_sanity  True if it has a rare ability to hunt at ANY sanity (Demon, Onryo)
  speeds      discrete hunt speeds in m/s, OR
  speed_range (lo, hi) for ghosts whose speed slides continuously
  los         True if it speeds up when it has line of sight (up to ~1.65x base)
  smudge      seconds a smudge stick blocks its next hunt (Spirit 180, Demon 60)
  note        short tell, shown next to the result
"""

EVIDENCE = [
    "EMF Level 5", "Spirit Box", "Ultraviolet", "Ghost Orbs",
    "Ghost Writing", "Freezing", "DOTS",
]

LOS_MAX_MULT = 1.65  # max line-of-sight acceleration (x base speed)


def _g(name, evidence, hunt_max=50, speeds=(1.7,), speed_range=None, los=True,
       any_sanity=False, smudge=90, note=""):
    return {
        "name": name, "evidence": list(evidence), "hunt_max": hunt_max,
        "speeds": tuple(speeds), "speed_range": speed_range, "los": los,
        "any_sanity": any_sanity, "smudge": smudge, "note": note,
    }


GHOSTS = [
    _g("Spirit", ["EMF Level 5", "Spirit Box", "Ghost Writing"], smudge=180,
       note="smudge blocks hunts for 180 s"),
    _g("Wraith", ["EMF Level 5", "Spirit Box", "DOTS"]),
    _g("Phantom", ["DOTS", "Spirit Box", "Ultraviolet"],
       note="vanishes from photos"),
    _g("Poltergeist", ["Spirit Box", "Ultraviolet", "Ghost Writing"],
       note="throws many objects"),
    _g("Banshee", ["DOTS", "Ghost Orbs", "Ultraviolet"],
       note="hunts by ONE player's sanity"),
    _g("Jinn", ["EMF Level 5", "Ultraviolet", "Freezing"], speeds=(1.7, 2.5),
       note="2.5 m/s with breaker ON and you far away"),
    _g("Mare", ["Spirit Box", "Ghost Orbs", "Ghost Writing"], hunt_max=60,
       note="60% dark / 40% lit room"),
    _g("Revenant", ["Ghost Orbs", "Ghost Writing", "Freezing"], speeds=(1.0, 3.0),
       los=False, note="1.0 m/s until it detects you, then 3.0"),
    _g("Shade", ["EMF Level 5", "Ghost Writing", "Freezing"], hunt_max=35,
       note="hunts only at 35% or lower"),
    _g("Demon", ["Freezing", "Ultraviolet", "Ghost Writing"], hunt_max=70,
       any_sanity=True, smudge=60, note="70%, rarely any sanity; smudge 60 s"),
    _g("Yurei", ["Ghost Orbs", "Freezing", "DOTS"]),
    _g("Oni", ["EMF Level 5", "Freezing", "DOTS"]),
    _g("Yokai", ["Spirit Box", "Ghost Orbs", "DOTS"], hunt_max=80,
       note="80% if you talk near it"),
    _g("Hantu", ["Ultraviolet", "Ghost Orbs", "Freezing"], speeds=(),
       speed_range=(1.4, 2.7), los=False, note="faster in cold rooms"),
    _g("Goryo", ["DOTS", "Ultraviolet", "EMF Level 5"],
       note="DOTS only seen via camera"),
    _g("Myling", ["EMF Level 5", "Ultraviolet", "Ghost Writing"],
       note="quiet footsteps (audible ~12 m, not 20 m)"),
    _g("Onryo", ["Spirit Box", "Ghost Orbs", "Freezing"], hunt_max=60,
       any_sanity=True, note="60%; hunts at any sanity on 3rd flame"),
    _g("The Twins", ["EMF Level 5", "Spirit Box", "Freezing"], speeds=(1.5, 1.9),
       note="1.5 or 1.9 m/s, never 1.7"),
    _g("Raiju", ["EMF Level 5", "Ghost Orbs", "DOTS"], hunt_max=65,
       speeds=(1.7, 2.5), los=False, note="2.5 m/s / 65% near electronics"),
    _g("Obake", ["EMF Level 5", "Ultraviolet", "Ghost Orbs"],
       note="can change model mid-hunt"),
    _g("The Mimic", ["Spirit Box", "Ultraviolet", "Freezing"], hunt_max=100,
       speeds=(1.7,), note="copies other ghosts; always shows fake Orbs"),
    _g("Moroi", ["Spirit Box", "Ghost Writing", "Freezing"], speeds=(),
       speed_range=(1.5, 2.25), note="faster as team sanity drops (max 3.71 w/ LoS)"),
    _g("Deogen", ["DOTS", "Ghost Writing", "Spirit Box"], hunt_max=40, speeds=(),
       speed_range=(0.4, 3.0), los=False, note="3.0 far away, 0.4 up close"),
    _g("Thaye", ["Ghost Orbs", "Ghost Writing", "DOTS"], hunt_max=75, speeds=(),
       speed_range=(1.0, 2.75), los=False,
       note="75% & 2.75 m/s young, 15% & 1.0 m/s aged"),
    _g("Gallu", ["EMF Level 5", "Ultraviolet", "Spirit Box"], hunt_max=60,
       speeds=(1.36, 1.7, 1.955), note="weakened 1.36 / normal 1.7 / enraged 1.96"),
    _g("Dayan", ["EMF Level 5", "Ghost Orbs", "Spirit Box"], hunt_max=65,
       speeds=(1.2, 1.7, 2.25), note="2.25 if you move nearby, 1.2 if you stand still"),
    _g("Obambo", ["Ghost Writing", "Ultraviolet", "DOTS"], hunt_max=65,
       speeds=(1.445, 1.955), note="calm 1.44 (10%) / aggressive 1.96 (65%)"),
    _g("Aswang", ["DOTS", "Freezing", "Ghost Writing"], speeds=(1.53,),
       note="1.53 m/s, accelerates faster"),
    _g("Deildegast", ["EMF Level 5", "Ghost Writing", "DOTS"], speeds=(),
       speed_range=(0.4, 3.0), los=False,
       note="3.0 m/s, -0.1 per object you used (min 0.4)"),
    _g("Kormos", ["Ghost Orbs", "Spirit Box", "Ultraviolet"], hunt_max=70,
       speeds=(1.7, 2.21), los=False, note="70% if you sprint in its room"),
]

assert len(GHOSTS) == 30
