import csv
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from cbb_tracker import boxscores, build, credits, espn, lines, props
from cbb_tracker.teams import find_game, same_team, team_key

UTC = timezone.utc


# ---------------------------------------------------------------- fixtures

def team(tid, abbr, name, conf, rank=99):
    loc, _, nick = name.rpartition(" ")
    return {"id": tid, "abbr": abbr, "name": name, "loc": loc, "nick": nick, "conf": conf, "rank": rank}


DUKE = team("150", "DUKE", "Duke Blue Devils", "2", 4)
UNC = team("153", "UNC", "North Carolina Tar Heels", "2")
KU = team("2305", "KU", "Kansas Jayhawks", "8", 7)
GRAM = team("2755", "GRAM", "Grambling Tigers", "26")
NIU = team("2459", "NIU", "Northern Illinois Huskies", "14")
MSU = team("127", "MSU", "Michigan State Spartans", "7")


def ev(eid, home, away, start="2026-11-05T00:30Z", state="pre", completed=False, hs=None, aw=None):
    def comp(side, t, score):
        return {"homeAway": side, "id": t["id"], "score": score, "curatedRank": {"current": t["rank"]},
                "team": {"id": t["id"], "abbreviation": t["abbr"], "displayName": t["name"], "location": t["loc"],
                         "name": t["nick"], "conferenceId": t["conf"]}}
    return {"id": eid, "date": start, "shortName": f"{away['abbr']} @ {home['abbr']}",
            "status": {"type": {"state": state, "completed": completed, "shortDetail": "Final" if completed else "7:30 PM"}},
            "competitions": [{"neutralSite": False, "venue": {"fullName": "Arena"},
                              "competitors": [comp("home", home, hs), comp("away", away, aw)]}]}


# ---------------------------------------------------------------- team names

def test_team_key_handles_known_naming_differences():
    assert team_key("Michigan St Spartans") == team_key("Michigan State Spartans")
    assert team_key("Mississippi Rebels") == team_key("Ole Miss Rebels")
    assert team_key("N.C. State Wolfpack") == team_key("NC State Wolfpack")
    assert team_key("Texas A&M Aggies") == team_key("Texas A&M Aggies")
    assert team_key("Miami (FL) Hurricanes") == team_key("Miami Hurricanes")
    assert same_team("Miami Hurricanes", "Miami (OH) RedHawks") == 0
    assert same_team("Michigan Wolverines", "Michigan State Spartans") == 0
    assert same_team("Washington Huskies", "UConn Huskies") == 0
    assert same_team("Texas A&M Aggies", "North Carolina A&T Aggies") == 0
    assert same_team("Ohio State Buckeyes", "Ohio St Buckeyes") == 2


def _espn(gid, home, away, start="2027-01-02T17:00Z"):
    return {"game_id": gid, "p4": True, "start_utc": start, "home": {"name": home}, "away": {"name": away}}


def test_school_only_event_names_match_the_right_game():
    """The feed dropped nicknames from event names by 2027-01-02, and no Power 4 game matched."""
    games = [_espn("isu", "Iowa State Cyclones", "Arizona Wildcats"), _espn("iowa", "Iowa Hawkeyes", "Ohio State Buckeyes"),
             _espn("ku", "Kansas Jayhawks", "West Virginia Mountaineers"), _espn("nc", "NC State Wolfpack", "Clemson Tigers"),
             _espn("miss", "Ole Miss Rebels", "Georgia Bulldogs"), _espn("pitt", "Pittsburgh Panthers", "Miami Hurricanes"),
             _espn("duke", "Duke Blue Devils", "California Golden Bears")]
    find = lambda h, a: (find_game(h, a, "2027-01-02T17:00:00Z", games) or {}).get("game_id")      # noqa: E731
    assert find("Iowa St.", "Arizona") == "isu" and find("Iowa", "Ohio St.") == "iowa" and find("Kansas", "West Virginia") == "ku"
    assert find("NC St.", "Clemson") == "nc" and find("Mississippi", "Georgia") == "miss" and find("Pittsburgh", "Miami FL") == "pitt"
    assert find("Cal", "Duke") == "duke"                                                     # either way round
    assert find("Kansas City", "West Virginia") is None                                      # a stray listing seen in the feed
    assert same_team("Iowa State Cyclones", "Iowa") == 0 and same_team("Miami (OH) RedHawks", "Miami") == 0
    assert same_team("Texas A&M Aggies", "Texas") == 0 and same_team("Georgia Tech Yellow Jackets", "Georgia") == 0


def test_run_fails_loudly_when_no_power4_game_matches_the_feed(tmp_path, monkeypatch):
    monkeypatch.setattr(props, "_get", lambda url, params, timeout=25: (200, [odds_event("e1", "Zzz", "Yyy", "2026-11-05T00:30:00Z")], {}))
    games = [_espn(str(i), f"Home {i} Team", f"Away {i} Side", "2026-11-05T00:30Z") for i in range(3)]
    out = props.run(tmp_path, [("K", "k1")], games, date(2026, 11, 4), datetime(2026, 11, 4, 20, tzinfo=UTC))
    assert out["status"] == "failed" and "none of 3" in out["errors"][0]


def test_find_game_either_orientation_and_fallbacks():
    games = [{"game_id": "g1", "start_utc": "2026-11-05T00:30Z", "home": {"name": "Duke Blue Devils"},
              "away": {"name": "Kansas Jayhawks"}, "p4": True},
             {"game_id": "g2", "start_utc": "2026-11-05T00:30Z", "home": {"name": "Michigan Wolverines"},
              "away": {"name": "Ole Miss Rebels"}, "p4": True}]
    assert find_game("Duke Blue Devils", "Kansas Jayhawks", "2026-11-05T00:30:00Z", games)["game_id"] == "g1"
    assert find_game("Kansas Jayhawks", "Duke Blue Devils", "2026-11-05T00:30:00Z", games)["game_id"] == "g1"   # neutral site, swapped
    assert find_game("Michigan Wolverines", "Mississippi Rebels", "2026-11-05T00:35:00Z", games)["game_id"] == "g2"
    # one team exact, the other named strangely, same start: still that team's game
    assert find_game("Duke Blue Devils", "Kansas Univ Jayhawks", "2026-11-05T00:30:00Z", games)["game_id"] == "g1"
    assert find_game("Duke Blue Devils", "Kansas Jayhawks", "2026-11-09T00:30:00Z", games) is None            # wrong day
    assert find_game("Gonzaga Bulldogs", "Baylor Bears", "2026-11-05T00:30:00Z", games) is None


# ---------------------------------------------------------------- ESPN parsing

def test_scoreboard_tags_power4_and_ranks():
    raw = {"events": [ev("1", DUKE, GRAM), ev("2", KU, DUKE), ev("3", NIU, GRAM)]}
    g = espn.parse_scoreboard(raw, date(2026, 11, 4))
    assert [x["p4"] for x in g] == [True, True, False]                         # either team in the Power 4
    assert g[0]["home"]["conf"] == "ACC" and g[0]["away"]["conf"] is None and g[0]["away"]["conf_id"] == "26"
    assert g[0]["home"]["rank"] == 4 and g[0]["away"]["rank"] is None         # ESPN's 99 means unranked
    assert g[1]["home"]["conf"] == "Big 12" and g[1]["date"] == "2026-11-04"
    assert [x["game_id"] for x in espn.p4_only(g)] == ["1", "2"]
    assert espn.is_p4(g[0], "both") is False and espn.is_p4(g[1], "both") is True


def test_power4_conference_ids():
    assert espn.P4_CONFERENCES == {"2": "ACC", "7": "Big Ten", "8": "Big 12", "23": "SEC"}


# ---------------------------------------------------------------- box scores

LABELS = ["MIN", "FG", "3PT", "FT", "OREB", "DREB", "REB", "AST", "STL", "BLK", "TO", "PF", "PTS"]


def summary():
    def grp(t, players):
        return {"team": {"id": t["id"], "abbreviation": t["abbr"]}, "statistics": [{"labels": LABELS, "athletes": players}]}
    star = {"athlete": {"id": "11", "displayName": "Cooper Star", "position": {"abbreviation": "F"}}, "starter": True,
            "stats": ["33", "8-15", "2-5", "5-6", "1", "6", "7", "3", "1", "1", "2", "2", "23"]}
    dnp = {"athlete": {"id": "12", "displayName": "Bench Guy"}, "starter": False, "didNotPlay": True, "stats": []}
    other = {"athlete": {"id": "21", "displayName": "Grambling Guard"}, "starter": True,
             "stats": ["30", "5-12", "1-4", "2-2", "0", "2", "2", "5", "2", "0", "3", "1", "13"]}
    return {"boxscore": {"players": [grp(DUKE, [star, dnp]), grp(GRAM, [other])]}}


def game_row(gid="g1", date_="2026-11-04"):
    h, a = {"team_id": "150", "abbr": "DUKE", "name": DUKE["name"], "score": 80}, {"team_id": "2755", "abbr": "GRAM", "name": GRAM["name"], "score": 60}
    return {"game_id": gid, "start_utc": "2026-11-05T00:30Z", "completed": True, "home": h, "away": a, "date": date_, "p4": True}


def test_parse_summary_keeps_points_only_and_marks_dnp():
    rows = boxscores.parse_summary(summary(), game_row())
    assert list(rows[0]) == boxscores.FIELDS + ["fga", "fta"]      # attempts go to shots.csv, not player_games.csv
    by = {r["player"]: r for r in rows}
    assert by["Cooper Star"]["pts"] == 23 and by["Cooper Star"]["played"] is True and by["Cooper Star"]["opp"] == "GRAM"
    assert by["Bench Guy"]["played"] is False
    assert by["Grambling Guard"]["home_away"] == "away" and by["Grambling Guard"]["pts"] == 13


def test_days_to_fetch_always_recent_and_skips_closed_days():
    today = date(2026, 11, 10)
    days = boxscores.days_to_fetch(today, {"2026-11-02", "2026-11-03", "2026-11-04"})
    assert days[-2:] == [date(2026, 11, 9), date(2026, 11, 10)]
    assert date(2026, 11, 3) not in days and date(2026, 11, 5) in days
    assert boxscores.days_to_fetch(date(2026, 11, 1), set()) == []              # before opening day
    long_ago = boxscores.days_to_fetch(date(2027, 3, 1), set())
    assert len(long_ago) == boxscores.MAX_DAYS_PER_RUN and long_ago[-1] == date(2027, 3, 1)


def test_boxscore_run_is_idempotent_and_closes_old_days(tmp_path, monkeypatch):
    finals = [game_row("g1", "2026-11-03"), {**game_row("g2", "2026-11-04"), "p4": True}]
    sb = boxscores.Scoreboards(fetch=lambda d: None)
    sb.get = lambda d: [g for g in finals if g["date"] == d.isoformat()]
    calls = []
    monkeypatch.setattr(boxscores, "get_json", lambda url, params=None, **k: (calls.append(url) or (summary(), {})))
    out = boxscores.run(tmp_path, date(2026, 11, 6), sb, [])
    assert out["new_games"] == 2 and out["player_rows"] == 6
    rows = list(csv.DictReader((tmp_path / "player_games.csv").open()))
    assert {r["game_date"] for r in rows} == {"2026-11-03", "2026-11-04"}
    state = json.loads((tmp_path / "boxscore_state.json").read_text())
    assert state["done"] == ["g1", "g2"] and "2026-11-03" in state["days_done"]
    n = len(calls)
    out2 = boxscores.run(tmp_path, date(2026, 11, 6), sb, [])                    # nothing new: no summary refetched
    assert out2["new_games"] == 0 and len(calls) == n
    assert json.loads((tmp_path / "games.json").read_text())["g1"]["final"] is True


# ---------------------------------------------------------------- props

NOW = datetime(2026, 11, 4, 14, 30, tzinfo=UTC)          # 8:30 AM Central


def odds_event(eid, home, away, start):
    return {"id": eid, "commence_time": start, "home_team": home, "away_team": away}


def espn_game(gid, home, away, start, p4=True):
    return {"game_id": gid, "start_utc": start, "p4": p4, "home": {"name": home}, "away": {"name": away}}


def test_classify_keeps_power4_and_reports_unknown_names():
    games = [espn_game("g1", "Duke Blue Devils", "Grambling Tigers", "2026-11-05T00:30Z"),
             espn_game("g2", "Northern Illinois Huskies", "Grambling Tigers", "2026-11-05T01:00Z", p4=False)]
    events = [odds_event("e1", "Duke Blue Devils", "Grambling Tigers", "2026-11-05T00:30:00Z"),
              odds_event("e2", "Northern Illinois Huskies", "Grambling Tigers", "2026-11-05T01:00:00Z"),
              odds_event("e3", "Zzyzx State Wizards", "Nowhere Tech Owls", "2026-11-05T02:00:00Z"),
              odds_event("e4", "Duke Blue Devils", "Grambling Tigers", "2026-11-03T00:30:00Z")]   # already started
    p4, unmatched = props.classify(events, games, NOW, NOW + timedelta(days=2))
    assert [e["id"] for e, _ in p4] == ["e1"] and unmatched == ["Nowhere Tech Owls @ Zzyzx State Wizards"]


def test_plan_props_are_morning_only_and_keep_retrying_until_tip():
    g = {"p4": True}
    far = odds_event("a", "H", "A", "2026-11-05T00:30:00Z")                            # 6:30 PM Central, today
    near = odds_event("b", "H", "A", "2026-11-04T15:20:00Z")                           # 50 min out: still a morning pull
    tomorrow = odds_event("c", "H", "A", "2026-11-06T00:30:00Z")                       # a different Central day
    assert props.PROP_PULLS == ("morning",)
    out = props.plan([(far, g), (near, g), (tomorrow, g)], set(), {}, NOW)
    assert sorted((e["id"], t) for e, _, t in out) == [("a", "morning"), ("b", "morning")]    # never "pregame"
    assert props.plan([(far, g)], {("a", "morning")}, {}, NOW) == []                   # already captured
    assert props.plan([(far, g)], set(), {"a": NOW - timedelta(minutes=20)}, NOW) == []     # asked 20 min ago, empty
    assert len(props.plan([(far, g)], set(), {"a": NOW - timedelta(minutes=70)}, NOW)) == 1
    assert props.plan([(far, g)], set(), {}, datetime(2026, 11, 4, 13, 0, tzinfo=UTC)) == []   # 7:00 AM Central: too early


def test_pregame_props_can_be_switched_back_on(monkeypatch):
    monkeypatch.setattr(props, "PROP_PULLS", ("morning", "pregame"))
    g = {"p4": True}
    near = odds_event("b", "H", "A", "2026-11-04T15:20:00Z")
    assert [t for _, _, t in props.plan([(near, g)], set(), {}, NOW)] == ["pregame"]


def test_credits_never_eat_into_nba_pregame_needs():
    now = NOW
    keep = props.nba.GUARD_RESERVE
    assert props.credits_ok(keep + 1, now, "morning") and props.credits_ok(None, now, "pregame")
    assert not props.credits_ok(keep, now, "morning") and not props.credits_ok(keep, now, "pregame")


def odds_body(eid, player="Cooper Star", line=22.5):
    def outcome(side, price):
        return {"name": side, "description": player, "price": price, "point": line}
    return {"id": eid, "commence_time": "2026-11-05T00:30:00Z", "home_team": "Duke Blue Devils", "away_team": "Grambling Tigers",
            "bookmakers": [{"key": "draftkings", "markets": [{"key": "player_points", "last_update": "x",
                                                               "outcomes": [outcome("Over", -115), outcome("Under", -105)]}]}]}


def test_run_pulls_points_for_power4_only_and_retries_empties_hourly(tmp_path, monkeypatch):
    events = [odds_event("e1", "Duke Blue Devils", "Grambling Tigers", "2026-11-05T00:30:00Z"),
              odds_event("e2", "Northern Illinois Huskies", "Grambling Tigers", "2026-11-05T01:00:00Z")]
    games = [espn_game("g1", "Duke Blue Devils", "Grambling Tigers", "2026-11-05T00:30Z"),
             espn_game("g2", "Northern Illinois Huskies", "Grambling Tigers", "2026-11-05T01:00Z", p4=False)]
    seen, posted = [], {"yes": False}

    def fake_get(url, params, timeout=25.0):
        seen.append((url, dict(params)))
        hdr = {"x-daily-remaining": "19000", "x-requests-last": "1"}
        if url.endswith("/events"):
            return 200, events, hdr
        if url.endswith("/odds") and "/events/" not in url:
            return 200, [], {"x-daily-remaining": "18998", "x-requests-last": "2"}     # bulk spreads/totals: nothing posted
        if posted["yes"]:
            return 200, odds_body("e1"), hdr
        return 200, {"id": "e1", "bookmakers": []}, hdr

    monkeypatch.setattr(props, "_get", fake_get)
    keys = [("ODDS_API_KEY", "k1")]
    s = props.run(tmp_path, keys, games, date(2026, 11, 4), NOW)
    odds_calls = [u for u, _ in seen if "/events/" in u and u.endswith("/odds")]
    assert odds_calls == [f"{props.BASE}/events/e1/odds"]                              # the mid-major game is never pulled
    assert [p["markets"] for u, p in seen if "/events/" in u][-1] == "player_points" and s["status"] == "ok" and s["p4_events"] == 1
    assert s["pulled"][0]["status"] == "empty"

    seen.clear()
    props.run(tmp_path, keys, games, date(2026, 11, 4), NOW + timedelta(minutes=15))   # too soon to ask again
    assert not [u for u, _ in seen if "/events/" in u and u.endswith("/odds")]

    posted["yes"] = True
    seen.clear()
    s = props.run(tmp_path, keys, games, date(2026, 11, 4), NOW + timedelta(minutes=60))
    assert s["pulled"][0] == {"matchup": "Grambling Tigers @ Duke Blue Devils", "type": "morning", "status": "ok", "rows": 2}
    caps = list(csv.DictReader((tmp_path / "prop_captures.csv").open()))
    assert {c["market"] for c in caps} == {"player_points"} and {c["pull_type"] for c in caps} == {"morning"}
    seen.clear()
    props.run(tmp_path, keys, games, date(2026, 11, 4), NOW + timedelta(minutes=75))   # captured: not pulled again
    assert not [u for u, _ in seen if "/events/" in u and u.endswith("/odds")]


def test_run_without_keys_does_nothing(tmp_path):
    assert props.run(tmp_path, [], [], date(2026, 11, 4), NOW)["status"] == "no_key"


# ---------------------------------------------------------------- build

def w(path, rows):
    if not rows:
        return
    with path.open("w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0]))
        wr.writeheader()
        wr.writerows(rows)


def cap(book, side, point, price, mb=60, pull_type="pregame", at="2026-11-04T23:30:00Z", player="Cooper Star", market="player_points"):
    return {"captured_at": at, "event_id": "e1", "commence_utc": "2026-11-05T00:30:00Z", "minutes_before": mb,
            "home_team": "Duke Blue Devils", "away_team": "Grambling Tigers", "book": book, "market": market, "player": player,
            "side": side, "point": point, "price": price, "market_updated": "", "pull_type": pull_type}


def boxrow(aid, name, pts, played="True", team_="DUKE", opp="GRAM", ha="home"):
    return {"game_id": "g1", "game_date": "2026-11-04", "start_utc": "2026-11-05T00:30Z", "team_id": "150", "team": team_,
            "opp": opp, "home_away": ha, "athlete_id": aid, "player": name, "position": "F", "starter": "True", "played": played,
            "dnp_reason": "" if played == "True" else "Coach's decision", "min": "30", "pts": pts}


def setup(tmp_path, caps, boxes, final=True):
    w(tmp_path / "prop_captures.csv", caps)
    w(tmp_path / "player_games.csv", boxes)
    (tmp_path / "games.json").write_text(json.dumps({"g1": {
        "date": "2026-11-04", "start": "2026-11-05T00:30Z", "home": "DUKE", "away": "GRAM", "home_name": "Duke Blue Devils",
        "away_name": "Grambling Tigers", "final": final, "hs": 80, "as": 60, "hc": "ACC", "hr": 4}}))


BNOW = datetime(2026, 11, 5, 12, 0, tzinfo=UTC)


def test_build_grades_points_with_dk_primary_and_morning_movement(tmp_path):
    setup(tmp_path, [cap("fanduel", "Over", 21.5, -110), cap("draftkings", "Over", 22.5, -115), cap("draftkings", "Under", 22.5, -105),
                     cap("draftkings", "Over", 21.5, -110, mb=400, pull_type="morning", at="2026-11-04T14:00:00Z"),
                     cap("draftkings", "Over", 99.5, -110, mb=-5)],
          [boxrow("11", "Cooper Star", "23")])
    d = build.build(tmp_path, BNOW)
    ln = d["lines"]["11"]["g1"]["player_points"]
    assert (ln["book"], ln["line"], ln["op"], ln["up"]) == ("draftkings", 22.5, -115, -105)        # in-game capture ignored
    assert ln["act"] == 23 and ln["res"] == "over" and ln["alt"]["fanduel"]["line"] == 21.5
    assert ln["am"]["line"] == 21.5                                                               # 8 AM line kept for movement
    assert d["markets"] == [{"id": "player_points", "short": "PTS", "label": "Points", "stat": "pts"}]
    assert d["games"]["g1"]["hc"] == "ACC" and d["logs"]["11"][0]["pts"] == 23


def test_build_void_push_pending_and_matches_swapped_odds_names(tmp_path):
    setup(tmp_path, [cap("draftkings", "Over", 23, -110)], [boxrow("11", "Cooper Star", "23")])
    assert build.build(tmp_path, BNOW)["lines"]["11"]["g1"]["player_points"]["res"] == "push"
    setup(tmp_path, [cap("draftkings", "Over", 23, -110)], [boxrow("11", "Cooper Star", "", played="False")])
    ln = build.build(tmp_path, BNOW)["lines"]["11"]["g1"]["player_points"]
    assert ln["res"] == "void" and ln["why"] == "Coach's decision"
    setup(tmp_path, [cap("draftkings", "Over", 23, -110)], [boxrow("11", "Cooper Star", "")], final=False)
    assert build.build(tmp_path, BNOW)["lines"]["11"]["g1"]["player_points"]["res"] == "pending"
    # the book lists the game with home and away reversed (neutral site) and a different school spelling
    c = {**cap("draftkings", "Over", 23, -110), "home_team": "Grambling Tigers", "away_team": "Duke Blue Devils"}
    setup(tmp_path, [c], [boxrow("11", "Cooper Star", "30")])
    assert build.build(tmp_path, BNOW)["lines"]["11"]["g1"]["player_points"]["res"] == "over"


def test_build_reports_unmatched_and_ignores_other_markets(tmp_path):
    other = {**cap("draftkings", "Over", 5.5, -110, market="player_rebounds")}
    ghost = {**cap("draftkings", "Over", 12.5, -110, player="Zed Nobody")}
    setup(tmp_path, [other, ghost, {**cap("draftkings", "Over", 9.5, -110), "event_id": "e9", "home_team": "Zzyzx Wizards", "away_team": "Nowhere Owls"}],
          [boxrow("11", "Cooper Star", "23")])
    d = build.build(tmp_path, BNOW)
    assert "player_rebounds" not in json.dumps(d["lines"])
    assert d["unmatched"]["players"] == ["Zed Nobody"] and d["unmatched"]["games"] == ["Nowhere Owls @ Zzyzx Wizards"]
    assert d["players"]["n:zed nobody"]["nolog"] is True


def test_build_drops_old_games_without_lines(tmp_path):
    setup(tmp_path, [], [boxrow("11", "Cooper Star", "23")])
    idx = json.loads((tmp_path / "games.json").read_text())
    idx["old"] = {**idx["g1"], "date": "2026-11-01"}
    (tmp_path / "games.json").write_text(json.dumps(idx))
    assert set(build.build(tmp_path, datetime(2026, 11, 20, tzinfo=UTC))["games"]) == set()
    assert set(build.build(tmp_path, datetime(2026, 11, 3, 12, tzinfo=UTC))["games"]) == {"g1", "old"}   # cutoff is Nov 1


# ---------------------------------------------------------------- whole run

def test_full_run_writes_power4_files_and_builds(tmp_path, monkeypatch):
    from cbb_tracker import __main__ as cli
    day = date(2026, 11, 4)
    slate = {"events": [ev("g1", DUKE, GRAM, state="post", completed=True, hs=80, aw=60), ev("g3", NIU, GRAM, state="post", completed=True, hs=70, aw=50)]}
    monkeypatch.setattr(espn, "fetch_scoreboard", lambda d: slate if d == day else {"events": []})
    monkeypatch.setattr(boxscores, "get_json", lambda url, params=None, **k: ({"athletes": []} if "roster" in url else summary(), {}))
    monkeypatch.delenv("ODDS_API_KEY", raising=False)
    for v in ("ODDS_API_KEY_2", "ODDS_API_KEY_3", "ODDS_API_KEY_4", "ODDS_API_KEY_5", "ODDS_API_KEY_6", "ODDS_API_KEY_20K"):
        monkeypatch.delenv(v, raising=False)
    assert cli.run(tmp_path, day) == 0
    today = json.loads((tmp_path / "latest" / "games_today.json").read_text())
    assert today["count"] == 1 and today["division_i_games"] == 2 and today["rows"][0]["game_id"] == "g1"   # NIU/Grambling dropped
    assert (tmp_path / "history" / "2026-11-04" / "games_today.json").exists()
    run = json.loads((tmp_path / "latest" / "run.json").read_text())
    assert run["sources"]["props"] == "no_key" and run["sources"]["boxscores"] == "ok" and run["boxscores"]["new_games"] == 1
    assert run["power4"] == ["ACC", "Big 12", "Big Ten", "SEC"]
    d = build.build(tmp_path, datetime(2026, 11, 5, 12, tzinfo=UTC))
    assert d["games"]["g1"]["final"] and d["logs"]["11"][0]["pts"] == 23 and "g3" not in d["games"]


# ---------------------------------------------------------------- game lines (spreads and totals)

def bulk_event(eid, spread=-7.5, total=151.5, start="2026-11-05T00:30:00Z"):
    def mk(key, outs):
        return {"key": key, "outcomes": outs}
    return {"id": eid, "commence_time": start, "home_team": "Duke Blue Devils", "away_team": "Grambling Tigers",
            "bookmakers": [{"key": "draftkings", "markets": [
                mk("spreads", [{"name": "Duke Blue Devils", "price": -110, "point": spread},
                               {"name": "Grambling Tigers", "price": -110, "point": -spread}]),
                mk("totals", [{"name": "Over", "price": -108, "point": total}, {"name": "Under", "price": -112, "point": total}])]}]}


def test_lines_due_8am_once_and_one_hour_before_tip():
    g = {"p4": True}
    evt = odds_event("a", "H", "A", "2026-11-05T00:30:00Z")                            # 6:30 PM Central
    early = datetime(2026, 11, 4, 13, 0, tzinfo=UTC)                                   # 7:00 AM Central
    assert lines.due([(evt, g)], {}, early) == (False, set())
    assert lines.due([(evt, g)], {}, NOW) == (True, set())                             # 8:30 AM Central
    assert lines.due([(evt, g)], {"morning_date": "2026-11-04"}, NOW) == (False, set())   # done today
    assert lines.due([(evt, g)], {"morning_try": NOW.isoformat()}, NOW + timedelta(minutes=20))[0] is False   # empty: wait
    assert lines.due([(evt, g)], {"morning_try": NOW.isoformat()}, NOW + timedelta(minutes=60))[0] is True
    near = datetime(2026, 11, 4, 23, 40, tzinfo=UTC)                                   # 50 min before tip
    assert lines.due([(evt, g)], {"morning_date": "2026-11-04"}, near) == (False, {"a"})
    assert lines.due([(evt, g)], {"morning_date": "2026-11-04", "pregame": ["a"]}, near) == (False, set())


def test_lines_run_one_bulk_call_serves_all_due_games_and_logs_credits(tmp_path, monkeypatch):
    g = {"p4": True}
    e1, e2 = odds_event("e1", "Duke Blue Devils", "Grambling Tigers", "2026-11-05T00:30:00Z"), odds_event("e2", "H", "A", "2026-11-05T01:00:00Z")
    calls = []

    def fake_get(url, params, timeout=25.0):
        calls.append((url, dict(params)))
        return 200, [bulk_event("e1"), bulk_event("e2"), bulk_event("other")], {"x-daily-remaining": "19998", "x-requests-last": "2"}

    monkeypatch.setattr(props, "_get", fake_get)
    st = lines.run(tmp_path, [("K", "k1")], [(e1, g), (e2, g)], {"K": 20000}, NOW)
    assert st["status"] == "ok" and st["pull_type"] == "morning" and st["credits_last"] == 1 and len(calls) == 1
    assert calls[0][0].endswith("/basketball_ncaab/odds") and calls[0][1]["markets"] == "spreads,totals"
    rows = list(csv.DictReader((tmp_path / "line_captures.csv").open()))
    assert {r["event_id"] for r in rows} == {"e1", "e2"} and {r["market"] for r in rows} == {"spreads", "totals"}   # "other" ignored
    assert lines.run(tmp_path, [("K", "k1")], [(e1, g), (e2, g)], {"K": 19998}, NOW + timedelta(minutes=5))["status"] == "not_due"
    assert len(calls) == 1
    near = datetime(2026, 11, 4, 23, 40, tzinfo=UTC)
    assert lines.run(tmp_path, [("K", "k1")], [(e1, g), (e2, g)], {"K": 19998}, near)["pull_type"] == "pregame"
    assert len(calls) == 2
    log = list(csv.DictReader((tmp_path / "lines_log.csv").open()))
    assert [r["pull_type"] for r in log] == ["morning", "pregame"] and {r["credits_last"] for r in log} == {"1"}


def test_lines_empty_morning_retries_and_low_credits_are_skipped(tmp_path, monkeypatch):
    g = {"p4": True}
    e1 = odds_event("e1", "Duke Blue Devils", "Grambling Tigers", "2026-11-05T00:30:00Z")
    monkeypatch.setattr(props, "_get", lambda *a, **k: (200, [], {"x-daily-remaining": "19998", "x-requests-last": "0"}))
    assert lines.run(tmp_path, [("K", "k1")], [(e1, g)], {"K": 20000}, NOW)["status"] == "empty"
    assert lines.run(tmp_path, [("K", "k1")], [(e1, g)], {"K": 20000}, NOW + timedelta(minutes=10))["status"] == "not_due"
    low = lines.run(tmp_path / "low", [("K", "k1")], [(e1, g)], {"K": 30}, NOW)
    assert low["status"] == "skipped"


def test_lines_failure_never_blocks_props_run(tmp_path, monkeypatch):
    events = [odds_event("e1", "Duke Blue Devils", "Grambling Tigers", "2026-11-05T00:30:00Z")]
    games = [espn_game("g1", "Duke Blue Devils", "Grambling Tigers", "2026-11-05T00:30Z")]

    def fake_get(url, params, timeout=25.0):
        hdr = {"x-daily-remaining": "19000", "x-requests-last": "1"}
        if url.endswith("/events"):
            return 200, events, hdr
        if url.endswith("/odds") and "/events/" not in url:
            return 500, None, hdr
        return 200, odds_body("e1"), hdr

    monkeypatch.setattr(props, "_get", fake_get)
    s = props.run(tmp_path, [("K", "k1")], games, date(2026, 11, 4), NOW)
    assert s["pulled"][0]["status"] == "ok" and s["lines"]["status"] == "failed" and s["status"] == "failed"
    assert (tmp_path / "prop_captures.csv").exists()


def test_game_lines_spread_is_espn_homes_when_the_feed_swaps_the_teams():
    from cbb_tracker.build import _game_lines
    base = {"event_id": "e", "commence_utc": "2026-12-12T20:00:00Z", "home_team": "Missouri Tigers", "away_team": "Nebraska Cornhuskers",
            "book": "draftkings", "market": "spreads", "price": "-110"}
    caps = [{**base, "captured_at": t, "minutes_before": mb, "pull_type": pt, "name": n, "point": p}
            for t, mb, pt, x in (("2026-12-12T14:00:00Z", "360", "morning", 5.0), ("2026-12-12T19:00:00Z", "60", "pregame", 5.5))
            for n, p in (("Missouri Tigers", str(x)), ("Nebraska Cornhuskers", str(-x)))]
    mr = [{"game_id": "g", "start_utc": "2026-12-12T20:00Z", "home": {"name": "Nebraska Cornhuskers"}, "away": {"name": "Missouri Tigers"}}]
    gl = _game_lines(caps, mr, {})["g"]
    assert gl["sp"] == -5.5 and gl["am"]["sp"] == -5.0 and gl["swap"] is True


@pytest.mark.parametrize("home, away, names, want", [
    ("Kentucky Wildcats", "Gardner-Webb Runnin\u00b4 Bulldogs", ["Gardner-Webb", "Kentucky"], "Kentucky"),
    ("South Carolina Gamecocks", "South Carolina State Bulldogs", ["South Carolina State", "South Carolina"], "South Carolina"),
    ("South Carolina State Bulldogs", "South Carolina Gamecocks", ["South Carolina State", "South Carolina"], "South Carolina State"),
    ("Miami-Florida Hurricanes", "North Carolina State Wolfpack", ["NC State", "Miami FL"], "Miami FL"),     # only the away name is recognized
    ("Arkansas Razorbacks", "Texas-Rio Grande Valley Vaqueros", ["UT Rio Grande Valley", "Arkansas"], "Arkansas"),
    ("Duke Blue Devils", "Kansas Jayhawks", ["Duke Blue Devils", "Kansas Jayhawks"], "Duke Blue Devils"),    # full names, as before 12/28
    ("Duke Blue Devils", "Kansas Jayhawks", ["Foo", "Bar"], None),                                           # no guess
    ("Duke Blue Devils", "Kansas Jayhawks", [], None),
])
def test_home_outcome_with_school_only_names(home, away, names, want):
    from cbb_tracker.teams import home_outcome
    assert home_outcome(names, home, away) == want
    assert home_outcome(names[::-1], home, away) == want


def test_game_lines_spread_from_school_only_names():
    from cbb_tracker.build import _game_lines
    mr = [{"game_id": "g", "start_utc": "2026-12-29T00:00Z", "home": {"name": "Kentucky Wildcats"}, "away": {"name": "Duke Blue Devils"}}]
    for h, a, swap in (("Kentucky Wildcats", "Duke Blue Devils", False), ("Duke Blue Devils", "Kentucky Wildcats", True)):
        caps = [{"event_id": "e", "commence_utc": "2026-12-29T00:00:00Z", "minutes_before": "58", "captured_at": "2026-12-28T23:02:00Z",
                 "home_team": h, "away_team": a, "book": "draftkings", "market": "spreads", "name": n, "point": p, "price": "-110",
                 "pull_type": "pregame"} for n, p in (("Duke", "-3.5"), ("Kentucky", "3.5"))]
        gl = _game_lines(caps, mr, {})["g"]
        assert gl["sp"] == 3.5 and bool(gl.get("swap")) is swap


def test_build_game_lines_home_spread_total_and_movement(tmp_path):
    from cbb_tracker.build import _game_lines
    caps = []
    for when, ptype, sp, tot in (("2026-11-04T14:00:00Z", "morning", -7.5, 151.5), ("2026-11-04T23:40:00Z", "pregame", -9.0, 153.0)):
        for r in lines.parse_rows([bulk_event("e1", sp, tot)], {"e1": ptype}, when, datetime(2026, 11, 4, 23, 40, tzinfo=UTC)):
            caps.append({k: str(v) for k, v in r.items()})
    mr = [{"game_id": "g1", "start_utc": "2026-11-05T00:30:00Z", "home": {"name": "Duke Blue Devils"}, "away": {"name": "Grambling Tigers"}}]
    gl = _game_lines(caps, mr, {})
    assert gl["g1"]["sp"] == -9.0 and gl["g1"]["tot"] == 153.0 and gl["g1"]["book"] == "draftkings" and gl["g1"]["pt"] == "pregame"
    assert gl["g1"]["am"]["sp"] == -7.5 and gl["g1"]["am"]["tot"] == 151.5


def test_early_line_only_when_espn_has_one():
    assert build._early({"spread": -2.5, "over_under": 153.5}) == {"sp": -2.5, "tot": 153.5}
    assert build._early({"over_under": 150}) == {"sp": None, "tot": 150}
    assert build._early(None) is None and build._early({"spread": None}) is None


def _link_row(book, market, name, point, price, url="auto", ev="e1", start="2026-11-05T00:30:00Z"):
    good = {"fanduel": "https://sportsbook.fanduel.com/addToBetslip?marketId=42.1&selectionId=7",
            "draftkings": "https://sportsbook.draftkings.com/?outcomes=0HC1P250_1"}[book]
    return {"captured_at": "2026-11-04T20:00:00Z", "event_id": ev, "commence_utc": start, "home_team": "Duke Blue Devils",
            "away_team": "Grambling Tigers", "book": book, "market": market, "name": name, "point": str(point), "price": str(price),
            "outcome_link": good if url == "auto" else url}


def test_game_bets_sides_per_book_links_checked_and_tipped_games_dropped():
    now = datetime(2026, 11, 4, 20, 5, tzinfo=UTC)
    rows = [_link_row("fanduel", "spreads", "Duke Blue Devils", -7.5, -110), _link_row("fanduel", "spreads", "Grambling Tigers", 7.5, -110),
            _link_row("draftkings", "spreads", "Duke", -7, -115), _link_row("draftkings", "spreads", "Grambling", 7, -105, url="https://evil.example/x"),
            _link_row("fanduel", "totals", "Over", 150.5, -110), _link_row("fanduel", "totals", "Under", 151.5, -110),      # don't mirror: dropped
            _link_row("draftkings", "totals", "Over", 151, -108)]
    game = {"game_id": "g1", "start_utc": "2026-11-05T00:30:00Z", "home": {"name": "Duke Blue Devils"}, "away": {"name": "Grambling Tigers"}}
    b = build._game_bets(rows, [game], now)["g1"]
    assert b["fanduel"]["h"]["pt"] == -7.5 and b["fanduel"]["a"]["pt"] == 7.5 and "o" not in b["fanduel"]
    assert b["draftkings"]["h"]["pt"] == -7 and b["draftkings"]["a"] == {"pt": 7.0, "price": -105.0, "url": None}
    assert b["draftkings"]["o"]["url"].startswith("https://sportsbook.draftkings.com/")
    swapped = {**game, "home": game["away"], "away": game["home"]}                       # ESPN lists them the other way round
    assert build._game_bets(rows, [swapped], now)["g1"]["draftkings"]["a"]["pt"] == -7
    assert build._game_bets(rows, [game], now + timedelta(hours=6)) == {}


def test_save_links_replaces_pulled_games_and_drops_tipped(tmp_path):
    now = datetime(2026, 11, 4, 20, tzinfo=UTC)
    lines.save_links(tmp_path, [_link_row("fanduel", "totals", "Over", 150, -110, ev=e, start=s) for e, s in
                                (("a", "2026-11-05T00:30:00Z"), ("b", "2026-11-05T01:30:00Z"), ("c", "2026-11-04T21:00:00Z"))], now)
    lines.save_links(tmp_path, [], now)
    lines.save_links(tmp_path, [_link_row("fanduel", "totals", "Over", 149, -110, ev="a")], now + timedelta(hours=2))
    got = {r["event_id"]: r["point"] for r in csv.DictReader((tmp_path / "game_links.csv").open())}
    assert got == {"a": "149", "b": "150"}


def test_lines_run_asks_for_ids_and_falls_back_without_them(tmp_path, monkeypatch):
    seen = []

    def fake_get(url, params, timeout=25):
        seen.append("includeBookIds" in params)
        return (422, None, {}) if "includeBookIds" in params else (200, [bulk_event("e1")], {})

    monkeypatch.setattr(props, "_get", fake_get)
    e1 = odds_event("e1", "Duke Blue Devils", "Grambling Tigers", "2026-11-05T00:30:00Z")
    assert lines.run(tmp_path, [("K", "k1")], [(e1, {"p4": True})], {"K": 20000}, NOW)["status"] == "ok" and seen == [True, False]
    assert "outcome_link" not in (tmp_path / "line_captures.csv").read_text().splitlines()[0]
    assert "outcome_link" in (tmp_path / "game_links.csv").read_text().splitlines()[0]


# ---------------------------------------------------------------- credit report

def test_credit_report_counts_college_spend_by_day_and_type(tmp_path):
    (tmp_path / "pull_log.csv").write_text("at,event_id,matchup,status,credits_last,pull_type\n"
                                           "2026-11-03T15:00:00Z,e1,x,ok,1,morning\n2026-11-03T16:00:00Z,e2,y,empty,0,morning\n"
                                           "2026-11-04T15:00:00Z,e3,z,ok,1,morning\n2026-11-04T16:00:00Z,e4,z,skipped,,morning\n")
    (tmp_path / "lines_log.csv").write_text("at,pull_type,status,credits_last\n2026-11-03T14:00:00Z,morning,ok,2\n"
                                            "2026-11-03T23:40:00Z,pregame,ok,2\n2026-11-04T14:00:00Z,morning,ok,2\n")
    (tmp_path / "credit_log.csv").write_text("at,K\n2026-11-02T20:00:00Z,20000\n2026-11-04T20:00:00Z,19950\n")
    s = credits.summarize(tmp_path, date(2026, 11, 2), date(2026, 11, 4))
    assert s["props"] == 2 and s["lines"] == 6 and s["balance_drop"] == 50 and s["empty_props"] == 1 and s["skipped"] == 1
    assert s["by_day"]["2026-11-03"] == {"props": 1.0, "lines": 4.0, "prop_pulls": 2, "line_pulls": 2}
    text = credits.render(s)
    assert "Total: 8" in text and "player points, morning" in text and "spreads+totals, pregame" in text
