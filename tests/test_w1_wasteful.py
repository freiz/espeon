"""scripts/paper/w1_wasteful.py: the three registered wasteful actions, judged at execution."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("w1", ROOT / "scripts" / "paper" / "w1_wasteful.py")
w1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(w1)

LOG = """|player|p1|A1|
|player|p2|B1|
|start
|switch|p1a: Blis|Blissey, F|300/300
|switch|p2a: Tusk|Great Tusk|100/100
|turn|1
|move|p1a: Blis|Soft-Boiled|p1a: Blis
|-fail|p1a: Blis
|move|p2a: Tusk|Stealth Rock|p1a: Blis
|-sidestart|p1: A1|move: Stealth Rock
|turn|2
|move|p1a: Blis|Stealth Rock|p2a: Tusk
|-sidestart|p2: B1|move: Stealth Rock
|-damage|p1a: Blis|200/300
|turn|3
|move|p1a: Blis|Stealth Rock|p2a: Tusk
|-fail|p1a: Blis
|move|p1a: Blis|Soft-Boiled|p1a: Blis
|-heal|p1a: Blis|300/300
|turn|4
|move|p1a: Blis|Thunder Wave|p2a: Tusk
|-status|p2a: Tusk|par
|turn|5
|move|p1a: Blis|Thunder Wave|p2a: Tusk
|-fail|p2a: Tusk|par
|move|p1a: Blis|Sleep Talk|p1a: Blis|[from]lockedmove
|move|p1a: Blis|Seismic Toss|p2a: Tusk|[from]Sleep Talk
|-sideend|p2: B1|Stealth Rock|[from] move: Rapid Spin|[of] p2a: Tusk
|turn|6
|move|p1a: Blis|Stealth Rock|p2a: Tusk
|-sidestart|p2: B1|move: Stealth Rock
"""


def test_the_three_measures_and_the_decision_count():
    ev = w1.events(LOG, "p1")
    assert ev["recovery_full_hp"] == 1  # turn 1 only (turn 3 healed from 200/300)
    assert ev["hazard_at_limit"] == 1  # turn 3 only (turn 6 after the Rapid Spin)
    assert ev["status_into_statused"] == 1  # turn 5 only
    assert ev["decisions"] == 7  # the move called by Sleep Talk is not a decision
    assert w1.events(LOG, "p2")["decisions"] == 1
