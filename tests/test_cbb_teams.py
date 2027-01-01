"""Team box scores, Barttorvik snapshot and parsing, pace/four-factor math, projection, ATS/OU, name matching."""
import json
from datetime import datetime, timezone

from cbb_tracker import team_metrics as tm, teamstats, torvik

LABELS = ["MIN", "FG", "3PT", "FT", "OREB", "DREB", "REB", "AST", "STL", "BLK", "TO", "PF", "PTS"]


def _grp(tid, abbr, players):
    return {"team": {"id": tid, "abbreviation": abbr}, "statistics": [{"labels": LABELS, "athletes": players}]}


def _ath(i, stats, starter=True):
    return {"athlete": {"id": str(i), "displayName": f"P{i}"}, "starter": starter, "stats": stats}


def summary():
    h = [_ath(1, ["200", "30-60", "8-20", "10-14", "8", "22", "30", "15", "5", "3", "10", "12", "78"])]
    a = [_ath(2, ["200", "25-55", "6-18", "12-16", "6", "20", "26", "12", "4", "2", "12", "14", "68"])]
    bench = {"athlete": {"id": "3", "displayName": "DNP"}, "starter": False, "didNotPlay": True, "stats": []}
    return {"boxscore": {"players": [_grp("150", "DUKE", h + [bench]), _grp("2755", "GRAM", a)]}}


GAME = {"game_id": "g1", "game_date": "2026-11-04", "start_utc": "2026-11-05T00:30Z",
        "home": {"team_id": "150", "abbr": "DUKE"}, "away": {"team_id": "2755", "abbr": "GRAM"}}


def test_team_rows_sum_players_and_skip_dnp():
    rows = {r["team"]: r for r in teamstats.team_rows(summary(), GAME)}
    d = rows["DUKE"]
    assert (d["fgm"], d["fga"], d["fg3m"], d["fg3a"], d["fta"], d["oreb"], d["dreb"], d["tov"], d["pts"]) == (30, 60, 8, 20, 14, 8, 22, 10, 78)
    assert d["players"] == 1 and d["home_away"] == "home" and rows["GRAM"]["opp"] == "DUKE"


def test_team_rows_empty_when_espn_sends_no_shot_data():
    s = summary()
    for g in s["boxscore"]["players"]:
        g["statistics"][0]["labels"] = ["MIN", "PTS"]
        for a in g["statistics"][0]["athletes"]:
            a["stats"] = a["stats"] and [a["stats"][0], a["stats"][-1]]
    assert teamstats.team_rows(s, GAME) == []


def test_run_backfills_without_touching_player_games_and_gives_up_after_three_tries(tmp_path):
    (tmp_path / "games.json").write_text(json.dumps({
        "g1": {"date": "2026-11-04", "start": "2026-11-05T00:30Z", "home": "DUKE", "away": "GRAM", "home_id": "150", "away_id": "2755", "final": True},
        "g2": {"date": "2026-11-05", "start": "2026-11-06T00:30Z", "home": "DUKE", "away": "GRAM", "home_id": "150", "away_id": "2755", "final": True}}))
    (tmp_path / "player_games.csv").write_text("game_id,pts\ng1,3\n")
    out = teamstats.run(tmp_path, fetch=lambda gid: summary() if gid == "g1" else {})
    assert out["new_games"] == 1 and out["unparsed"] == ["g2"]
    assert (tmp_path / "player_games.csv").read_text() == "game_id,pts\ng1,3\n"
    again = teamstats.run(tmp_path, fetch=lambda gid: {})            # g1 is done, g2 retried
    assert again["new_games"] == 0
    teamstats.run(tmp_path, fetch=lambda gid: {})
    assert teamstats.run(tmp_path, fetch=lambda gid: {})["queued"] == 0   # three failures: dropped from the queue
    assert (tmp_path / "team_games.csv").read_text().count("\n") == 3      # header + two teams, once


def _team_game_csv(path, n=6):
    rows = ["game_id,game_date,start_utc,team_id,team,opp,home_away,pts,min,fgm,fga,fg3m,fg3a,fta,oreb,dreb,reb,ast,stl,blk,tov,players"]
    for i in range(n):
        gid = f"g{i}"
        rows.append(f"{gid},2026-11-0{i+1},2026-11-0{i+1}T20:00Z,1,AAA,BBB,home,80,200,30,60,8,20,20,10,25,35,15,5,3,12,9")
        rows.append(f"{gid},2026-11-0{i+1},2026-11-0{i+1}T20:00Z,2,BBB,AAA,away,70,200,26,62,6,22,18,8,22,30,12,6,2,14,9")
    path.write_text("\n".join(rows) + "\n")


def test_summarize_pace_efficiency_and_four_factors(tmp_path):
    _team_game_csv(tmp_path / "team_games.csv", 6)
    paired = tm.pair_games(tm._read(tmp_path / "team_games.csv"))
    s = tm.summarize(paired["AAA"])
    # AAA: 60 - 10 + 12 + 0.475*20 = 71.5; BBB: 62 - 8 + 14 + 0.475*18 = 76.55; game = 74.025
    assert s["g"] == 6 and abs(s["pace"] - 74.0) < 0.1                       # 200 min = 40 min, so per-40 pace is the possessions
    assert abs(s["ortg"] - 100 * 80 / 74.025) < 0.1 and abs(s["drtg"] - 100 * 70 / 74.025) < 0.1
    assert s["efg"] == round(100 * (30 + 4) / 60, 1) and s["ftr"] == round(100 * 20 / 60, 1)
    assert s["orb"] == round(100 * 10 / (10 + 22), 1) and s["d_efg"] == round(100 * (26 + 3) / 62, 1)
    assert tm.summarize(paired["AAA"][-5:])["g"] == 5


def test_overtime_pace_is_per_forty():
    me = {"fga": 60, "oreb": 10, "tov": 12, "fta": 20, "pts": 80, "min": 225, "fgm": 30, "fg3m": 8, "fg3a": 20, "dreb": 25}
    g = {"me": me, "op": dict(me), "poss": 80.0, "len": 45.0}
    assert tm.summarize([g])["pace"] == round(40 * 80 / 45, 1)


def test_project_uses_ratings_tempo_and_home_court():
    h = {"adjoe": 120.0, "adjde": 95.0, "adjt": 70.0}
    a = {"adjoe": 105.0, "adjde": 105.0, "adjt": 66.0}
    p = tm.project(h, a, avg_eff=105.0, hca=3.5)
    assert p["poss"] == 68.0
    assert p["home"] == round(120 * 105 / 105 * 68 / 100 + 1.75, 1) and p["away"] == round(105 * 95 / 105 * 68 / 100 - 1.75, 1)
    assert abs(p["margin"] - (p["home"] - p["away"])) < 0.11 and abs(p["total"] - (p["home"] + p["away"])) < 0.11   # computed unrounded
    assert tm.project({**h, "adjt": None}, a, 105.0) is None and tm.project(h, {"adjoe": None}, 105.0) is None


CSV = "rank,team,conf,record,adjoe,oe Rank,adjde,de Rank,barthag,rank,proj. W,Proj. L,adjt,wab\n" + "\n".join(
    f"{i},{n},B10,5-1,{110 + i},1,{95 + i},1,0.9,{i},20,5,{68 + i % 3},1.5" for i, n in enumerate(
        ["Michigan St."] + [f"Team{j}" for j in range(110)] + ["Michigan", "Miami FL", "Miami OH", "Illinois", "Illinois St.", "Connecticut"], 1)) + "\n"


def test_torvik_parse_by_header_and_first_rank_column():
    rows = torvik.parse(CSV)
    r = rows[0]
    assert r["team"] == "Michigan St." and r["rank"] == 1.0 and r["adjoe"] == 111.0 and r["adjde"] == 96.0 and r["adjt"] == 69.0
    assert torvik.parse("a,b\n1,2\n") == []


def test_torvik_run_once_a_day_after_9_et_and_rejects_bad_files(tmp_path):
    early = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)          # 7 AM Eastern
    assert torvik.run(tmp_path, early, fetch=lambda u: CSV)["status"] == "not_due"
    now = datetime(2026, 12, 8, 15, 0, tzinfo=timezone.utc)
    assert torvik.run(tmp_path, now, fetch=lambda u: "<html>nope</html>")["status"] == "bad_file"
    seen = []
    assert torvik.run(tmp_path, now, fetch=lambda u: (seen.append(u), CSV)[1])["status"] == "ok"
    assert seen == ["https://barttorvik.com/2027_team_results.csv"]
    assert torvik.run(tmp_path, now, fetch=lambda u: 1 / 0)["status"] == "have_today"
    assert torvik.latest(tmp_path)[0] == "2026-12-08"


def test_match_uses_longest_whole_word_prefix():
    idx = torvik.index(torvik.parse(CSV))
    pick = lambda n: (torvik.match(n, idx) or {}).get("team")      # noqa: E731
    assert pick("Michigan State Spartans") == "Michigan St."
    assert pick("Michigan Wolverines") == "Michigan"
    assert pick("Illinois Fighting Illini") == "Illinois" and pick("Illinois State Redbirds") == "Illinois St."
    assert pick("Miami Hurricanes") == "Miami FL" and pick("Miami (OH) RedHawks") == "Miami OH"
    assert pick("UConn Huskies") == "Connecticut"
    assert pick("Nonexistent Tigers") is None


def test_build_teams_matchups_model_gap_and_ats_ou(tmp_path):
    _team_game_csv(tmp_path / "team_games.csv", 3)
    (tmp_path / "torvik").mkdir()
    (tmp_path / "torvik" / "2026-12-08.csv").write_text(CSV)
    games = {
        "g0": {"date": "2026-11-01", "start": "2026-11-01T20:00Z", "home": "AAA", "away": "BBB", "home_name": "Michigan State Spartans", "away_name": "Michigan Wolverines", "hc": "Big Ten", "final": True, "hs": 80, "as": 70},
        "up": {"date": "2026-12-09", "start": "2026-12-09T20:00Z", "home": "AAA", "away": "BBB", "home_name": "Michigan State Spartans", "away_name": "Michigan Wolverines", "final": False}}
    (tmp_path / "games.json").write_text(json.dumps(games))
    cbb = {"games": games, "game_lines": {"g0": {"sp": -7.5, "tot": 148.5, "book": "draftkings"}, "up": {"sp": -3.5, "tot": 150.5, "book": "draftkings", "am": {"sp": -4.0, "tot": 151.0}, "mb": 60}}}
    out = tm.build_teams(tmp_path, cbb, datetime(2026, 12, 8, 20, tzinfo=timezone.utc))
    m = {x["gid"]: x for x in out["matchups"]}
    assert m["g0"]["ats"] == "home" and m["g0"]["ou"] == "over"          # 10 > 7.5; 150 > 148.5
    up = m["up"]
    assert up["proj"]["margin"] and abs(up["gap_sp"] - (up["proj"]["margin"] - 3.5)) < 0.06
    assert abs(up["gap_tot"] - (up["proj"]["total"] - 150.5)) < 0.06 and up["am_sp"] == -4.0
    t = {x["abbr"]: x for x in out["teams"]}
    assert t["AAA"]["ats"] == [1, 0, 0] and t["BBB"]["ats"] == [0, 1, 0] and t["AAA"]["ou"] == [1, 0, 0]
    assert t["AAA"]["season"]["g"] == 3 and t["AAA"]["l5"] is None and t["AAA"]["tv_name"] == "Michigan St."
    assert out["torvik"]["asof"] == "2026-12-08" and out["model_version"] == tm.MODEL_VERSION == "2.0"

    assert set(out["previews"]) == {"up"} and out["previews"]["up"] == up["proj"]      # unplayed games only, same model line
    assert all(t[x]["tv"][f"{k}_rk"] >= 1 for x in ("AAA", "BBB") for k in ("adjoe", "adjde", "adjt"))
    better = min(("AAA", "BBB"), key=lambda x: t[x]["tv"]["adjde"])                    # fewer points allowed ranks higher
    other = "BBB" if better == "AAA" else "AAA"
    assert t[better]["tv"]["adjde_rk"] < t[other]["tv"]["adjde_rk"]

    # no captured line: still previewed, not a matchup, and an early ESPN line never turns into one
    games["up"]["early"] = {"sp": -2.5, "tot": 149.5}
    out = tm.build_teams(tmp_path, {**cbb, "game_lines": {}}, datetime(2026, 12, 8, 20, tzinfo=timezone.utc))
    assert set(out["previews"]) == {"up"} and out["matchups"] == []


def test_build_teams_without_ratings_or_box_scores_still_returns(tmp_path):
    out = tm.build_teams(tmp_path, {})
    assert out["teams"] == [] and out["matchups"] == [] and out["torvik"]["asof"] is None


def test_match_never_lands_on_a_different_school():
    names = ["California", "Cal Baptist", "Florida", "FIU", "Florida Atlantic", "South Carolina", "USC Upstate", "LSU", "New Orleans",
             "Texas A&M", "Texas A&M Corpus Chris", "Albany", "Penn", "Penn St."]
    idx = torvik.index([{"team": n} for n in names])
    pick = lambda n, f=torvik.match: (f(n, idx) or {}).get("team")      # noqa: E731
    for espn_name, want in {"California Baptist Lancers": "Cal Baptist", "California Golden Bears": "California", "Florida International Panthers": "FIU",
                            "Florida Gators": "Florida", "Florida Atlantic Owls": "Florida Atlantic", "South Carolina Upstate Spartans": "USC Upstate",
                            "LSU New Orleans Privateers": "New Orleans", "Texas A&M-Corpus Christi Islanders": "Texas A&M Corpus Chris",
                            "UAlbany Great Danes": "Albany", "Pennsylvania Quakers": "Penn", "Penn State Nittany Lions": "Penn St."}.items():
        assert pick(espn_name) == want
    assert pick("Florida Gulf Coast Eagles") is None                                      # not in this file: no rating beats Florida's
    assert pick("California Baptist Lancers", torvik.match_prefix) == "California"        # v1.0's matcher, kept as it shipped


def test_team_colors_fetch_fallback_and_glow(tmp_path):
    from cbb_tracker import colors
    games = {"g": {"home": "HOU", "home_id": "248", "away": "ZZZ", "away_id": "999999"},
             "x": {"home": "DUP", "home_id": "2", "away": "DUP", "away_id": "9"}}
    assert colors.glow_by_abbr(tmp_path, games) == {"HOU": "#c8102e"}                      # Stix's table; unknown and shared abbreviations left out
    raw = {"sports": [{"leagues": [{"teams": [{"team": {"id": str(i), "color": "592D82", "alternateColor": "b1b3b3"}} for i in range(120)]
                                    + [{"team": {"id": "999999", "color": "041e42", "alternateColor": "c5b783"}}]}]}]}
    now = datetime(2026, 12, 25, 15, tzinfo=timezone.utc)
    assert colors.run(tmp_path, now, lambda: {"sports": []})["status"] == "bad_file" and not (tmp_path / "team_colors.json").exists()
    assert colors.run(tmp_path, now, lambda: raw)["status"] == "ok" and colors.run(tmp_path, now, lambda: 1 / 0)["status"] == "have"
    assert colors.glow_by_abbr(tmp_path, games)["ZZZ"] == "#c5b783"                        # navy is too dark to show: the alternate
    assert colors.glow(["000000", "ffffff"]) is None
