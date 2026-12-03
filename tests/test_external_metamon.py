"""eval.external's Metamon lane (2026-11-12, #55): Metamon plays the teams we assign, in the match
order -- one file per match, numbered, in a team set of its cache that evaluate_seq.py takes in
file order -- with the right role and port."""

from pathlib import Path

from alpha_poke.eval import external
from alpha_poke.eval.arena import Match


def test_metamon_gets_the_teams_in_the_match_order(tmp_path, monkeypatch):
    pool = tmp_path / "pool"
    pool.mkdir()
    for k in range(2):
        for x in "ab":
            (pool / f"pair{k:03d}_{x}.txt").write_text(f"team {k}{x}\n", encoding="utf-8")
    monkeypatch.setattr(external, "METAMON", tmp_path / "metamon")
    run_dir = tmp_path / "run1"
    matches = [Match(0, 0, "pair000_a", "pair000_b", True), Match(0, 1, "pair000_b", "pair000_a", False),
               Match(1, 0, "pair001_a", "pair001_b", True)]  # fmt: skip
    opp = {"kind": "metamon", "agent": "Kakuna", "temperature": None, "gpu": True}
    cmd, cwd, env, label = external._opponent_cmd(opp, 8003, "mm1", "ab1", True, matches, str(pool),
                                                  run_dir, 0)  # fmt: skip
    team_dir = tmp_path / "metamon" / "cache" / "teams" / "alphapoke_run1_lane0_r0" / "gen9ou"
    files = sorted(team_dir.glob("*.gen9ou_team"))
    assert [f.read_text().strip() for f in files] == ["team 0b", "team 0a", "team 1b"]
    assert (
        cmd[cmd.index("--role") + 1] == "acceptor" and cmd[cmd.index("--total_battles") + 1] == "3"
    )
    assert cmd[cmd.index("--team_set") + 1] == "alphapoke_run1_lane0_r0"
    assert env["METAMON_SHOWDOWN_PORT"] == "8003" and env["HF_HUB_OFFLINE"] == "1"
    assert Path(cwd) == tmp_path / "metamon" and label == "metamon(Kakuna)"
    cmd2, *_ = external._opponent_cmd(opp | {"gpu": False}, 8003, "mm1", "ab1", False, matches,
                                      str(pool), tmp_path / "run2", 1)  # fmt: skip
    assert cmd2[cmd2.index("--role") + 1] == "challenger"
