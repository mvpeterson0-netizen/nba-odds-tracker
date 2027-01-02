"""Rundown and team profiles: player averages, absences, deciding edge, flags, groups of games, and no network use."""
import csv
import json
from datetime import date, datetime, timezone

from cbb_tracker import boxscores, poll, scouting, teamstats
from tests.test_cbb_teams import GAME, summary

NOW = datetime(2026, 12, 2, 15, tzinfo=timezone.utc)


def _write(path, rows):
    with path.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def _scout(tmp_path, star_sits=3, sp=7.5, games=8):
    """ISU hosts KU `games` times, one a day; ISU wins all but the first by 10. Ace sits out the last `star_sits`, and Sub scores more then."""
    gs, pg, tg, mu = {}, [], [], []
    for i in range(games):
        gid, day = f"g{i}", f"2026-11-{20 + i:02d}"
        gs[gid] = {"date": day, "start": f"{day}T20:00Z", "home": "ISU", "away": "KU", "hs": 70 if i else 60, "as": 60 if i else 70, "hc": "Big 12", "ac": "Big 12",
                   "hr": None, "ar": 9, "final": True, "hloc": "Iowa State", "aloc": "Kansas"}
        mu.append({"gid": gid, "sp": sp})
        sits = i >= games - star_sits
        for aid, name, team, pts, mins in (("1", "Ace", "ISU", 20, 32), ("2", "Sub", "ISU", 18 if sits else 8, 30), ("3", "Jay", "KU", 15, 30)):
            out = aid == "1" and sits
            pg.append({"game_id": gid, "athlete_id": aid, "player": name, "position": "G", "team": team, "starter": str(not out), "played": str(not out),
                       "min": "" if out else mins, "pts": "" if out else pts})
        base = {"game_id": gid, "min": 200, "fgm": 24, "fga": 60, "fg3m": 6, "fg3a": 20, "fta": 10, "oreb": 8, "dreb": 20, "tov": 10}
        tg += [{**base, "team": "ISU", "pts": gs[gid]["hs"]}, {**base, "team": "KU", "pts": gs[gid]["as"], "tov": 25 if i else 10}]
    gs["next"] = {"date": "2026-12-02", "start": "2026-12-03T01:00Z", "home": "KU", "away": "ISU", "hc": "Big 12", "ac": "Big 12", "hr": 9, "ar": None, "final": False}
    (tmp_path / "games.json").write_text(json.dumps(gs))
    _write(tmp_path / "player_games.csv", pg)
    _write(tmp_path / "team_games.csv", tg)
    (tmp_path / "roster_moves.json").write_text(json.dumps({"players": {"3": {"name": "Jay", "team": "KU", "from": "Iowa State"}}}))
    season = {"g": games, **{k: 50.0 for k in scouting.FACTORS}}
    teams = {"teams": [{"abbr": a, "name": a, "conf": "Big 12", "season": season, "tv": {"rank": 10, "adjoe": 120.0, "adjde": 95.0, "adjt": 68.0, "adjoe_rk": 5, "adjde_rk": 3, "adjt_rk": r}} for a, r in (("ISU", 10), ("KU", 365))],
             "matchups": mu, "torvik": {"teams": 365}}
    return scouting.Scout(tmp_path, {"games": gs}, teams, NOW)


def test_absence_shows_record_and_who_scored_more(tmp_path):
    s = _scout(tmp_path)
    a, = s.absences("ISU")
    assert (a["name"], a["missed"], a["rec"]) == ("Ace", 3, [3, 0])
    assert a["up"] == {"id": "2", "name": "Sub", "was": 8.0, "now": 18.0}
    assert s.roster("ISU")["1"]["pts"] == 20 and s.roster("ISU")["1"]["reb"] is None      # no player_stats.csv yet: left blank, not zero


def test_build_covers_profile_recap_and_look_ahead(tmp_path):
    d = _scout(tmp_path).build()
    t = d["teams"]["ISU"]
    assert t["rec"] == "7-1" and t["crec"] == "7-1" and [p["name"] for p in t["starters"]] == ["Sub"] and t["next"] == "next"
    assert t["edge"]["d_tov"] == {"won": [7, 0], "lost": [0, 0]}                         # even turnovers in the loss count as neither
    n = d["nights"][0]
    assert n["date"] == "2026-11-27" and len(d["nights"]) == scouting.DAYS_KEPT
    y = n["games"][0]["why"]
    assert n["games"][0]["flags"] == ["Upset"] and y["t"].startswith("ISU's turnover pressure (#1 P4 [[d_tov]]) was the difference maker. 25 TO forced")
    assert y["more"] == ["Also: 16 FTM v 6."]
    assert [(p["name"], p["avg"]) for p in n["games"][0]["top"]["ISU"]] == [("Sub", 10.9)]
    assert n["ex"][0]["name"] == "Jay" and n["ex"][0]["ex"] == "ISU"
    assert d["ahead"][0]["games"][0]["out"]["ISU"][0]["name"] == "Ace"
    c = d["ahead"][0]["games"][0]["clash"][0]
    assert (c["t"], c["a"]["ab"], c["a"]["m"], c["a"]["r"], c["b"]["m"], c["b"]["r"]) == ("Strength v strength", "ISU", "adjoe", 5, "adjde", 3)
    assert all(g in d["games"] for g in [r["gid"] for r in n["games"]] + t["recent"])


def test_first_missed_game_and_return_are_reported_once(tmp_path):
    s = _scout(tmp_path)
    assert [a["t"] for a in s.availability(["g5"])] == ["out"] and s.availability(["g6"]) == []
    row = s.box["g7"]["1"]
    row.update(played=True, min=30.0, pts=22.0)
    assert [(a["t"], a["n"], a["had"]) for a in s.availability(["g7"])] == [("back", 2, 22.0)]


def test_even_game_with_small_spread_has_no_flags(tmp_path):
    s = _scout(tmp_path, sp=-2.5)
    s.games["g7"]["ar"] = None
    assert s.recap("g7")["flags"] == [] and "dog" not in s.recap("g7")


def test_empty_data_still_builds(tmp_path):
    d = scouting.Scout(tmp_path, {}, {}, NOW).build()
    assert d["nights"] == [] and d["teams"] == {} and d["meet"] == []


def test_teamstats_saves_player_lines_and_refetches_old_games_once(tmp_path):
    (tmp_path / "games.json").write_text(json.dumps({"g1": {"date": "2026-11-04", "start": GAME["start_utc"], "home": "DUKE", "away": "GRAM", "home_id": "150", "away_id": "2755", "final": True}}))
    teamstats.run(tmp_path, fetch=lambda gid: summary())
    rows = list(csv.DictReader((tmp_path / "player_stats.csv").open()))
    assert [(r["athlete_id"], r["reb"], r["ast"], r["fg3m"]) for r in rows] == [("1", "30", "15", "8"), ("2", "26", "12", "6")]
    (tmp_path / "player_stats.csv").unlink()                                             # a game saved before player lines existed
    teamstats.run(tmp_path, fetch=lambda gid: summary())
    assert (tmp_path / "team_games.csv").read_text().count("\n") == 3                    # team rows are not written twice
    assert len((tmp_path / "player_stats.csv").read_text().splitlines()) == 3
    assert teamstats.run(tmp_path, fetch=lambda gid: 1 / 0)["queued"] == 0


def test_games_are_in_tip_order_and_poll_replaces_listing_ranks(tmp_path):
    _scout(tmp_path)
    (tmp_path / "poll.json").write_text(json.dumps({"date": "2026-12-02", "ranks": [{"rank": 4, "abbr": "ISU", "name": "Iowa State", "rec": "7-1"}]}))
    gs = json.loads((tmp_path / "games.json").read_text())
    gs["early"] = {**gs["next"], "start": "2026-12-02T17:00Z"}
    s = scouting.Scout(tmp_path, {"games": gs}, {"teams": [{"abbr": a, "name": a, "conf": "Big 12", "season": {"g": 8}} for a in ("ISU", "KU")]}, NOW)
    assert [g["gid"] for g in s.ahead("2026-12-02")["games"]] == ["early", "next"]
    assert s.ap["ISU"] == 4 and s.ap["KU"] is None                                       # KU's listing rank is dropped once the poll is saved


def _side(ab, rank=None):
    return {"abbr": ab, "loc": ab.title(), "rank": rank, "record": "5-1"}


def test_poll_keeps_this_weeks_ranks_and_sweeps_once_a_day(tmp_path):
    wed, calls = date(2026, 12, 2), []

    def fetch(d):
        calls.append(d)
        return [{"date": d.isoformat(), "home": _side("SJU", 7), "away": _side("XX")}] if d.day == 1 else []
    poll.run(tmp_path, wed, [{"date": "2026-12-02", "home": _side("ILL", 1), "away": _side("KU")}, {"date": "2026-11-29", "home": _side("OLD", 3), "away": _side("YY")}], fetch)
    saved = json.loads((tmp_path / "poll.json").read_text())
    assert [(r["rank"], r["abbr"]) for r in saved["ranks"]] == [(1, "ILL"), (7, "SJU")]
    n = len(calls)
    poll.run(tmp_path, wed, [], fetch)
    assert len(calls) == n and len(json.loads((tmp_path / "poll.json").read_text())["ranks"]) == 2


def test_year_in_school():
    assert boxscores._year({"experience": {"years": 4, "displayValue": "Senior", "abbreviation": "SR"}}) == "Sr"
    assert boxscores._year({"experience": {"years": 1}}) == "Fr" and boxscores._year({}) is None
