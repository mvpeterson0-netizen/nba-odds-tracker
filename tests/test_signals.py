from pathlib import Path

from nba_tracker import signals

DATA = Path(__file__).resolve().parents[1] / "data"


def test_signals_build_shape():
    d = signals.build(DATA)
    ids = [s["id"] for s in d["signals"]]
    assert ids == [s["id"] for s in signals.SIGNALS] and len(set(ids)) == len(signals.SIGNALS) == 9
    for s in d["signals"]:
        assert s["kind"] in ("team", "player") and s["gates"]
        for b in s["bets"]:
            assert b["res"] in ("W", "L", "P") and b["wk"] >= 1
            assert (b["u"] == -1.0) if b["res"] == "L" else (b["u"] >= 0)


def test_grade():
    assert signals._grade(1.5, -110) == ("W", round(100 / 110, 4))
    assert signals._grade(-0.5, -110) == ("L", -1.0)
    assert signals._grade(0, -110) == ("P", 0.0)


def test_team_plays_carry_slip_links(tmp_path):
    import shutil
    shutil.copytree(DATA, tmp_path / "d", ignore=shutil.ignore_patterns("history", "cbb", "odds_log"))
    shutil.copytree(DATA / "odds_log", tmp_path / "d" / "odds_log")
    (tmp_path / "d" / "game_links.csv").unlink(missing_ok=True)   # live pulls write this file; keep the test independent of it
    base = signals.build(tmp_path / "d")
    plays = [p for s in base["signals"] if s["kind"] == "team" for p in s["plays"]]
    if not plays:
        return   # no upcoming team plays in this snapshot
    assert all(p.get("links") is None for p in plays)   # no game_links.csv yet


def _rows(mins, starters):
    return [{"min": str(m), "starter": "True" if st else "False"} for m, st in zip(mins, starters)]


def test_minutes_drop_gate():
    # bench, last 3 avg 12 vs earlier avg 22 -> -10
    assert signals.minutes_drop(_rows([22, 22, 22, 12, 12, 12], [0] * 6)) == -10
    # a starter (starts 3 of 6 = 50%) is not bench
    assert signals.minutes_drop(_rows([22, 22, 22, 12, 12, 12], [1, 1, 1, 0, 0, 0])) is None
    # fewer than 6 played games: no signal
    assert signals.minutes_drop(_rows([22, 22, 12, 12, 12], [0] * 5)) is None
    # DNPs (no minutes) do not count as played games
    assert signals.minutes_drop(_rows([22, 22, 22, 0, 12, 12, 12], [0] * 7)) == -10


def test_center_side_gate():
    assert signals.center_side("C", ["POR", 21, 10, 1.0]) == "Over"
    assert signals.center_side("C", ["POR", 30, 9, 1.0]) is None       # too few graded props behind the rank
    assert signals.center_side("C", ["POR", 20, 30, 1.0]) is None
    assert signals.center_side("C", ["DEN", 10, 2, -1.0]) == "Under"
    assert signals.center_side("C", ["DEN", 11, 20, -1.0]) is None
    assert signals.center_side("F", ["POR", 30, 20, 1.0]) is None
    assert signals.center_side("C", None) is None


def test_over_signal_grades_the_over():
    sigs = {s["id"]: s for s in signals.build(DATA)["signals"]}
    assert sigs["NBA-TH-017"]["bets"] and sigs["NBA-TH-018"]["bets"]
    for sid, side in (("NBA-TH-017", 1), ("NBA-TH-018", -1)):
        for b in sigs[sid]["bets"]:
            assert b["pick"].startswith("Over" if side == 1 else "Under") and b["mk"] == "pts"
            diff = side * (b["actual"] - b["line"])
            assert b["res"] == ("W" if diff > 0 else "L" if diff < 0 else "P")
