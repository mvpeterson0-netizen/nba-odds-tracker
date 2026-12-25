"""Version registry is frozen, projections are logged once and only before tip, and scoring follows the declared rules."""
import csv
from datetime import datetime, timezone

import pytest

from cbb_tracker import model_score, models, projlog, torvik

CSV = "rank,team,conf,record,adjoe,oe Rank,adjde,de Rank,barthag,rank,adjt,wab\n" + "\n".join(
    f"{i},{n},B10,5-1,{a},1,{d},1,0.9,{i},{t},1.0" for i, (n, a, d, t) in enumerate(
        [("Michigan St.", 118.0, 96.0, 70.0), ("Michigan", 108.0, 103.0, 66.0)] + [(f"Team{j}", 106.0, 106.0, 68.0) for j in range(110)], 1)) + "\n"
NOW = datetime(2026, 12, 9, 15, 0, tzinfo=timezone.utc)
GAME = {"start": "2026-12-09T23:00Z", "home": "MSU", "away": "MICH", "home_name": "Michigan State Spartans", "away_name": "Michigan Wolverines", "final": False}


def _setup(tmp_path):
    (tmp_path / "torvik").mkdir()
    (tmp_path / "torvik" / "2026-12-09.csv").write_text(CSV)


def _rows(tmp_path):
    with (tmp_path / projlog.LOG).open(newline="") as f:
        return list(csv.DictReader(f))


def test_v1_0_is_frozen():
    """If this fails, v1.0 was edited. Register a new version instead; v1.0 has projections being scored."""
    h = {"adjoe": 118.0, "adjde": 96.0, "adjt": 70.0}
    a = {"adjoe": 108.0, "adjde": 103.0, "adjt": 66.0}
    assert models.fn("1.0")(h, a, 106.0) == {"poss": 68.0, "home": 79.7, "away": 64.8, "margin": 15.0, "total": 144.5}
    assert models.MODELS["1.0"]["params"] == {"hca": 3.5} and models.CURRENT in models.MODELS


def test_v2_0_is_frozen():
    """If this fails, v2.0 was edited. Register a new version instead."""
    h = {"adjoe": 118.0, "adjde": 96.0, "adjt": 70.0}
    a = {"adjoe": 108.0, "adjde": 103.0, "adjt": 66.0}
    f = models.fn("2.0")
    assert f(h, a, 106.0, {"avg_adjt": 68.0, "neutral": False}) == {"poss": 67.9, "home": 80.8, "away": 63.6, "margin": 17.2, "total": 144.4}
    assert f(h, a, 106.0, {"avg_adjt": 68.0, "neutral": True})["margin"] == 13.7                    # the 3.5 home swing is gone
    assert f({**h, "adjt": 74.0}, {**a, "adjt": 74.0}, 106.0, {"avg_adjt": 68.0})["poss"] == 80.5    # two fast teams: faster than either
    assert f(h, {**a, "adjt": None}, 106.0, {"avg_adjt": 68.0}) is None and f(h, a, 106.0, {"avg_adjt": None}) is None
    assert models.MODELS["2.0"]["params"] == {"hca": 3.5, "stretch": 1.2}
    assert models.MODELS["1.0"]["match"] == "prefix" and models.MODELS["2.0"]["match"] == "alias"


@pytest.fixture
def only_v1(monkeypatch):
    monkeypatch.delitem(models.MODELS, "2.0")


def test_each_version_keeps_its_own_matcher_and_neutral_reaches_v2(tmp_path):
    (tmp_path / "torvik").mkdir()
    (tmp_path / "torvik" / "2026-12-09.csv").write_text(CSV.replace("Team0,", "California,").replace("Team1,", "Cal Baptist,"))
    line = {"sp": -13.5, "tot": 147.5, "pt": "pregame"}
    cbu = {**GAME, "away_name": "California Baptist Lancers", "neu": True}
    app = {**GAME, "away_name": "App State Mountaineers"}                       # v1.0 never matched it, and this file has no row for it
    assert projlog.record(tmp_path, {"g1": cbu, "g2": app}, {"g1": line, "g2": line}, NOW)["unmatched"] == ["App State Mountaineers"]
    r = {x["model_version"]: x for x in _rows(tmp_path)}
    assert set(r) == {"1.0", "2.0"} and {x["game_id"] for x in r.values()} == {"g1"}
    assert r["2.0"]["neutral"] == "1" and float(r["2.0"]["avg_adjt"]) > 60


def test_closed_log_spread_sign_is_turned_back_for_swapped_games_only(tmp_path):
    keys = ["game_id", "model_version", "stage", "logged_at", "proj_margin", "mkt_spread", "gap_sp"]
    with (tmp_path / projlog.LEGACY).open("w", newline="") as f:
        w = csv.writer(f)
        w.writerows([keys, ["s", "1.0", "pregame", "x", "8.8", "5.5", "14.3"], ["n", "1.0", "pregame", "x", "8.8", "5.5", "14.3"]])
    before = (tmp_path / projlog.LEGACY).read_text()
    r = {x["game_id"]: x for x in projlog.read_log(tmp_path, {"s": {"swap": True}, "n": {}})}
    assert (r["s"]["mkt_spread"], r["s"]["gap_sp"]) == ("-5.5", "3.3") and r["n"]["mkt_spread"] == "5.5"
    assert (tmp_path / projlog.LEGACY).read_text() == before


def test_log_writes_both_stages_with_inputs_and_is_idempotent(tmp_path, only_v1):
    _setup(tmp_path)
    line = {"sp": -13.5, "tot": 147.5, "pt": "pregame", "book": "draftkings", "cap": "2026-12-09T22:00:00Z", "mb": 60, "am": {"sp": -14.0, "tot": 148.0}}
    out = projlog.record(tmp_path, {"g1": GAME}, {"g1": line}, NOW)
    assert out["logged"] == 2
    r = {x["stage"]: x for x in _rows(tmp_path)}
    assert r["pregame"]["mkt_spread"] == "-13.5" and r["morning"]["mkt_spread"] == "-14.0"
    p = r["pregame"]
    assert p["model_version"] == "1.0" and p["torvik_asof"] == "2026-12-09" and p["h_adjoe"] == "118.0" and p["a_adjt"] == "66.0"
    pr = models.fn("1.0")({"adjoe": 118.0, "adjde": 96.0, "adjt": 70.0}, {"adjoe": 108.0, "adjde": 103.0, "adjt": 66.0}, float(p["avg_eff"]))
    assert p["avg_eff"] == "106.125" and p["proj_margin"] == str(pr["margin"]) == "14.9"          # league average adjoe of this fixture file
    assert p["gap_sp"] == str(round(pr["margin"] - 13.5, 1)) == "1.4" and p["gap_tot"] == str(round(pr["total"] - 147.5, 1))
    assert projlog.record(tmp_path, {"g1": GAME}, {"g1": line}, NOW)["logged"] == 0          # nothing is written twice
    assert len(_rows(tmp_path)) == 2


def test_nothing_logged_after_tip_for_finals_without_ratings_or_unmatched_teams(tmp_path):
    line = {"sp": -3.5, "tot": 140.0, "pt": "pregame"}
    assert projlog.record(tmp_path, {"g1": GAME}, {"g1": line}, NOW)["status"] == "no_ratings"
    _setup(tmp_path)
    after = datetime(2026, 12, 9, 23, 0, tzinfo=timezone.utc)
    assert projlog.record(tmp_path, {"g1": GAME}, {"g1": line}, after)["logged"] == 0           # at tip: too late
    assert projlog.record(tmp_path, {"g1": {**GAME, "final": True}}, {"g1": line}, NOW)["logged"] == 0
    out = projlog.record(tmp_path, {"g1": {**GAME, "home_name": "Nowhere Tigers"}}, {"g1": line}, NOW)
    assert out["logged"] == 0 and out["unmatched"] == ["Nowhere Tigers"]
    assert not (tmp_path / projlog.LOG).exists() and not (tmp_path / projlog.LEGACY).exists()


def test_morning_only_game_logs_morning_stage(tmp_path, only_v1):
    _setup(tmp_path)
    projlog.record(tmp_path, {"g1": GAME}, {"g1": {"sp": -4.0, "tot": 145.0, "pt": "morning", "cap": "x", "mb": 540}}, NOW)
    assert [x["stage"] for x in _rows(tmp_path)] == ["morning"]
    projlog.record(tmp_path, {"g1": GAME}, {"g1": {"sp": -3.5, "tot": 145.5, "pt": "pregame", "am": {"sp": -4.0, "tot": 145.0}}}, NOW)
    assert sorted(x["stage"] for x in _rows(tmp_path)) == ["morning", "pregame"]               # morning is not logged again


def test_every_registered_version_is_logged_so_old_ones_keep_being_scored(tmp_path, monkeypatch):
    _setup(tmp_path)
    monkeypatch.setitem(models.MODELS, "1.1", {"fn": lambda h, a, e: {"poss": 70.0, "home": 80.0, "away": 70.0, "margin": 10.0, "total": 150.0}, "params": {}, "since": "x"})
    projlog.record(tmp_path, {"g1": GAME}, {"g1": {"sp": -3.5, "tot": 145.5, "pt": "pregame"}}, NOW)
    assert sorted(x["model_version"] for x in _rows(tmp_path)) == ["1.0", "1.1", "2.0"]


def _row(gid, stage, margin, sp, total, tot, ver="1.0"):
    return {"logged_at": "2026-12-09T15:00:00+00:00", "game_id": gid, "model_version": ver, "stage": stage, "proj_margin": margin, "mkt_spread": sp,
            "proj_total": total, "mkt_total": tot, "gap_sp": round(margin + sp, 1), "gap_tot": round(total - tot, 1)}


def test_score_follows_declared_rules():
    games = {"a": {"final": True, "hs": 80, "as": 70}, "b": {"final": True, "hs": 70, "as": 75}, "c": {"final": True, "hs": 70, "as": 66},
             "d": {"final": False}}
    rows = [
        _row("a", "morning", 10.0, -6.0, 150.0, 140.0), _row("a", "pregame", 9.0, -6.5, 148.0, 141.0),   # pregame row wins; lean HOME 2.5, Over 7
        _row("b", "pregame", -2.0, -3.0, 140.0, 146.0),                  # lean AWAY 5 (gap -5); away won outright -> W; Under 6, total 145 -> W
        _row("c", "pregame", 6.0, -4.0, 130.0, 136.0),                   # lean HOME 2; margin +4 vs -4 line: push; total 136 vs 136: push on Under lean
        _row("d", "pregame", 3.0, -3.0, 140.0, 140.0),                   # not final: pending
        _row("a", "pregame", 20.0, -6.5, 150.0, 141.0, ver="2.0"),
    ]
    s = model_score.score(rows, games)
    v = s["1.0"]
    assert v["scored"] == 3 and v["pending"] == 1
    # a: margin 10, model 9, market gives 10 - 6.5 = 3.5 vs -6.5 line -> market error = margin + sp = 3.5; b: margin -5, model -2; c: margin 4, model 6
    assert v["spread"]["n"] == 3 and v["spread"]["mae_model"] == round((1 + 3 + 2) / 3, 2)
    assert v["spread"]["mae_market"] == round((3.5 + 8 + 0) / 3, 2) and v["spread"]["bias_model"] == round((1 - 3 - 2) / 3, 2)
    # spread leans: a home gap 2.5, home covers by 3.5 -> w; b away gap -5, margin+sp=-8 -> away covers -> w; c gap 2 push
    assert (v["spread_leans"]["0.0"]["w"], v["spread_leans"]["0.0"]["l"], v["spread_leans"]["0.0"]["p"]) == (2, 0, 1)
    assert v["spread_leans"]["4.0"]["w"] == 1 and v["spread_leans"]["2.0"]["p"] == 1
    # totals: a over lean 7 (148 vs 141), total 150 -> over -> w; b under lean 6 (140 vs 146), total 145 -> under -> w; c gap -6 under, push
    assert v["total_leans"]["0.0"]["w"] == 2 and v["total_leans"]["6.0"]["w"] == 2 and v["total_leans"]["0.0"]["p"] == 1
    assert v["spread_leans"]["0.0"]["pct"] == 100.0 and v["spread_leans"]["0.0"]["ci"][0] < 50 < v["spread_leans"]["0.0"]["ci"][1] + 60
    assert s["2.0"]["scored"] == 1


def test_wilson_interval_and_empty_scorecard():
    lo, hi = model_score.wilson(30, 50)
    assert 46 < lo < 47 and 72 < hi < 73
    assert model_score.wilson(0, 0) is None and model_score.score([], {}) == {}
