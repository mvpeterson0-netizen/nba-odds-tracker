import csv
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from cbb_tracker import shots
from nba_tracker import build, defense, tracking

HEAD = ["PLAYER_ID", "PLAYER_NAME", "TEAM_ID", "TEAM_ABBREVIATION", "GP", "AST", "POTENTIAL_AST"]


def box(gid, day, ast="5", player="Jalen Brunson", aid="1", played="True"):
    return {"game_id": gid, "game_date": day, "team": "NY", "opp": "SA", "home_away": "home", "athlete_id": aid,
            "player": player, "played": played, "ast": ast}


def totals(gp, ast, pot, name="Jalen Brunson"):
    return tracking.parse_passing({"resultSets": [{"headers": HEAD, "rowSet": [[9, name, 1, "NYK", gp, ast, pot]]}]})


def test_potential_assists_are_the_change_in_totals():
    rows = [box("a", "2026-12-20", "5"), box("b", "2026-12-22", "7")]
    seen = {"9": [10, 50, 90, "2026-12-18"]}
    assert tracking.step_assists(totals(11, 55, 101), rows, seen) == [{"game_id": "a", "athlete_id": "1", "value": 11}]
    assert tracking.step_assists(totals(11, 55, 101), rows, seen) == []            # nothing new: nothing written twice
    assert tracking.step_assists(totals(12, 62, 113), rows, seen) == [{"game_id": "b", "athlete_id": "1", "value": 12}]


def test_two_games_in_one_step_or_a_mismatch_stay_blank():
    rows = [box("a", "2026-12-20", "5"), box("b", "2026-12-22", "7"), box("c", "2026-12-23", "3")]
    seen = {"9": [10, 50, 90, "2026-12-18"]}
    assert tracking.step_assists(totals(12, 62, 113), rows, seen) == []
    assert seen["9"][3] == "2026-12-22"
    assert tracking.step_assists(totals(13, 65, 120), rows, seen) == [{"game_id": "c", "athlete_id": "1", "value": 7}]
    seen = {"9": [10, 50, 90, "2026-12-22"]}
    assert tracking.step_assists(totals(11, 59, 101), rows, seen) == []            # assists don't match the box score


def track_file(n):
    p = {"firstName": "Jalen", "familyName": "Brunson", "statistics": {"reboundChancesTotal": n}}
    return {"boxScorePlayerTrack": {"homeTeam": {"players": [p]}, "awayTeam": {"players": []}}}


def test_run_joins_games_waits_for_files_and_is_throttled(tmp_path):
    rows = [box("a", "2026-12-20"), box("b", "2026-12-22"), box("z", "2026-12-21")]
    with (tmp_path / "player_games.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    (tmp_path / "tracking").mkdir()
    (tmp_path / "tracking/nba_games.json").write_text(json.dumps(
        {"001": "2026-12-20|SAS|NYK", "002": "2026-12-22|SAS|NYK", "003": "2026-12-21|SAS|NYK"}))

    def fetch(url):
        if "001" in url:
            return track_file(8)
        if "003" in url:
            return track_file(0)          # all zeros: no tracking that night
        if "passing" in url:
            return {"resultSets": [{"headers": HEAD, "rowSet": []}]}
        raise RuntimeError("404")
    now = datetime(2026, 12, 23, 15, tzinfo=timezone.utc)
    assert tracking.run(tmp_path, now, fetch)["reb_rows"] == 1
    assert tracking.load(tmp_path) == {("a", "1"): {"rc": 8.0}}
    assert tracking.run(tmp_path, now + timedelta(minutes=15), fetch) == {"status": "not_due"}
    assert tracking.run(tmp_path, now + timedelta(hours=2), fetch)["reb_rows"] == 0     # not appended again


def test_source_down_is_reported_not_raised(tmp_path):
    def down(url):
        raise RuntimeError("down")
    assert tracking.run(tmp_path, fetch=down)["status"] == "failed"


def test_college_attempts_saved_and_caught_up(tmp_path):
    with (tmp_path / "player_games.csv").open("w", newline="") as f:
        w = csv.writer(f); w.writerow(["game_id", "game_date"]); w.writerows([["g1", "2026-12-20"], ["g2", "2026-12-21"], ["old", "2026-11-05"]])
    row = lambda g: {"game_id": g, "athlete_id": "7", "played": True, "fga": 12, "fta": 4}
    shots.append(tmp_path, [row("g1"), {**row("g1"), "athlete_id": "8", "played": False, "fga": None}])
    asked = []
    shots.catch_up(tmp_path, date(2026, 12, 24), lambda g: asked.append(g) or [row(g)])
    assert asked == ["g2"]                 # not the one already saved, nor one from long ago
    assert shots.load(tmp_path) == {("g1", "7"): {"fga": 12, "fta": 4}, ("g2", "7"): {"fga": 12, "fta": 4}}


def test_board_gets_last_five_lines_without_the_history_file():
    days = [f"2026-12-{d:02d}" for d in range(10, 18)]
    d = {"games": {x: {"date": x} for x in days}, "logs": {"1": [{"g": x, "d": x, "p": x != days[3]} for x in days[:-1]]},
         "lines": {"1": {x: {"player_points": {"line": float(i)}} for i, x in enumerate(days)}}}
    last = build.board_lines(d, {"1": {days[-1]: {}}})["1"]["player_points"]
    assert sorted(last) == [days[1], days[2], days[4], days[5], days[6]]      # the game he missed doesn't count


def test_board_defense_ranks_prefer_the_frozen_ones():
    frozen = {"r": {"player_points|G": [["NY", 30, 9, 1.0], ["SA", 1, 0, None]]}}
    b = defense.board({"games": {}, "players": {}, "lines": {}, "logs": {}, "defense": {"2026-12-24": frozen}},
                      datetime(2026, 12, 24, 18, tzinfo=timezone.utc))
    assert b["2026-12-24"]["player_points|G"] == {"NY": 30}                   # a team with no games gets no rank
    assert set(b) == {"2026-12-23", "2026-12-24", "2026-12-25"}
