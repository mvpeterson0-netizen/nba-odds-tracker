from datetime import datetime, timezone

from nba_tracker import props

NOW = datetime(2026, 10, 22, 23, 0, tzinfo=timezone.utc)
EVENTS = [
    {"id": "soon", "commence_time": "2026-10-23T01:30:00Z", "home_team": "Oklahoma City Thunder", "away_team": "Denver Nuggets"},
    {"id": "started", "commence_time": "2026-10-22T23:00:00Z", "home_team": "A", "away_team": "B"},
    {"id": "later", "commence_time": "2026-10-23T23:00:00Z", "home_team": "C", "away_team": "D"},
]
EVENT_ODDS = {"id": "soon", "commence_time": "2026-10-23T01:30:00Z", "home_team": "Oklahoma City Thunder",
              "away_team": "Denver Nuggets", "bookmakers": [{"key": "draftkings", "markets": [
                  {"key": "player_points", "last_update": "x", "outcomes": [
                      {"name": "Over", "description": "Nikola Jokic", "price": -115, "point": 27.5},
                      {"name": "Under", "description": "Nikola Jokic", "price": -105, "point": 27.5}]}]}]}


def fake_get_factory(calls, odds_codes):
    def fake_get(url, params, timeout=25.0):
        calls.append((url, params["apiKey"]))
        if url.endswith("/markets"):
            return 200, {"bookmakers": [{"key": "draftkings", "markets": [{"key": "player_blocks"}, {"key": "player_points"}]}]}, \
                {"x-daily-remaining": "399", "x-requests-last": "1"}
        if url.endswith("/events"):
            rem = {"k1": "0", "k2": "400"}[params["apiKey"]]
            return 200, EVENTS, {"x-daily-remaining": rem, "x-requests-last": "0"}
        code = odds_codes.pop(0)
        if code == 200:
            return 200, EVENT_ODDS, {"x-daily-remaining": "396", "x-requests-last": "1"}
        return code, None, {}
    return fake_get


def test_pulls_only_due_game_with_richest_key(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(props, "_get", fake_get_factory(calls, [200]))
    s = props.run(tmp_path, [("ODDS_API_KEY", "k1"), ("ODDS_API_KEY_2", "k2")], NOW)
    assert s["status"] == "ok" and s["due"] == 1
    odds_calls = [c for c in calls if c[0].endswith("/odds")]
    assert odds_calls == [(props.BASE + "/events/soon/odds", "k2")]   # k1 has no requests left
    caps = next((tmp_path / "prop_captures").glob("*.csv")).read_text().splitlines()
    assert len(caps) == 3 and "Nikola Jokic" in caps[1] and ",150," in caps[1]  # 150 min before tip
    # Second run: already captured, nothing pulled.
    calls.clear()
    s2 = props.run(tmp_path, [("ODDS_API_KEY", "k1"), ("ODDS_API_KEY_2", "k2")], NOW)
    assert s2["due"] == 0 and not [c for c in calls if "/events/" in c[0]]   


def test_falls_back_to_next_key_on_429(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(props, "_get", fake_get_factory(calls, [429]))
    s = props.run(tmp_path, [("ODDS_API_KEY", "k1"), ("ODDS_API_KEY_2", "k2")], NOW)
    # k2 failed with 429; k1 has nothing left -> logged, retried next run
    assert s["pulled"][0]["status"] in ("failed", "no_credits")
    assert ("soon", "pregame") not in props.done_pulls(tmp_path)[0]


def test_budget_priorities():
    from datetime import datetime, timezone
    now = datetime(2026, 10, 22, 23, 0, tzinfo=timezone.utc)   # ~9 days left in the month
    core = props.CORE
    assert props.budget(5000, now, "pregame") == core and props.budget(5000, now, "morning") == core
    assert props.budget(485, now, "morning") == core
    # Very low: morning skipped to protect pre-game pulls; pre-game still core.
    assert props.budget(20, now, "morning") is None
    assert props.budget(20, now, "pregame") == core
    assert props.budget(None, now, "morning") == core


def test_plan_morning_and_pregame():
    from datetime import datetime, timezone
    ev = lambda i, t: {"id": i, "commence_time": t, "home_team": "H", "away_team": "A"}
    events = [ev("tonight", "2026-10-23T23:00:00Z"), ev("late", "2026-10-24T02:00:00Z"),
              ev("tomorrow", "2026-10-24T23:00:00Z")]
    early = datetime(2026, 10, 23, 11, 30, tzinfo=timezone.utc)     # 6:30 AM CDT
    assert props.plan(events, set(), early) == []
    eight = datetime(2026, 10, 23, 12, 0, tzinfo=timezone.utc)      # 7:00 AM CDT
    got = [(e["id"], t) for e, t in props.plan(events, set(), eight)]
    assert got == [("tonight", "morning"), ("late", "morning")]      # 9 PM CDT tip is still today
    assert props.plan(events, {("tonight", "morning"), ("late", "morning")}, eight) == []
    hour_before = datetime(2026, 10, 23, 22, 0, tzinfo=timezone.utc)
    got = [(e["id"], t) for e, t in props.plan(events, {("tonight", "morning"), ("late", "morning")}, hour_before)]
    assert got == [("tonight", "pregame")]
    # Morning never pulled (e.g. props posted late): still no morning pull inside the pre-game window.
    got = [(e["id"], t) for e, t in props.plan(events, set(), hour_before)]
    assert got == [("tonight", "pregame"), ("late", "morning")]


def test_lines_due():
    from datetime import datetime, timezone
    from nba_tracker.__main__ import lines_due
    t = lambda s: datetime.fromisoformat(s).replace(tzinfo=timezone.utc)
    assert not lines_due(t("2026-10-23T11:30"), t("2026-10-22T23:00"))           # 6:30 AM CDT
    assert lines_due(t("2026-10-23T12:05"), t("2026-10-22T23:00"))               # 7:05 AM CDT
    assert not lines_due(t("2026-10-23T15:00"), t("2026-10-23T12:05"))
    assert not lines_due(t("2026-10-23T22:00"), t("2026-10-23T12:05"))           # once a day only


def test_empty_logged_once(tmp_path, monkeypatch):
    def empty_get(url, params, timeout=25.0):
        if url.endswith("/events"):
            return 200, EVENTS, {"x-daily-remaining": "400"}
        return 200, {**EVENT_ODDS, "bookmakers": []}, {"x-daily-remaining": "400", "x-requests-last": "0"}
    monkeypatch.setattr(props, "_get", empty_get)
    props.run(tmp_path, [("ODDS_API_KEY", "k")], NOW)
    props.run(tmp_path, [("ODDS_API_KEY", "k")], NOW)
    lines = (tmp_path / "pull_log.csv").read_text().splitlines()
    assert len(lines) == 2 and ",empty," in lines[1] and lines[1].endswith(",morning")


def test_migrates_old_files(tmp_path):
    old = "at,event_id,matchup,commence_utc,minutes_before,status,markets,rows,credits_last,credits_remaining,key,note\n" \
          "2026-10-22T22:50:40Z,e1,A @ B,2026-10-22T23:10:00Z,19,ok,player_points,10,4,490,ODDS_API_KEY,\n"
    (tmp_path / "pull_log.csv").write_text(old)
    props.migrate_columns(tmp_path / "pull_log.csv", props.PULL_FIELDS)
    assert props.done_pulls(tmp_path)[0] == {("e1", "pregame")}


def test_fanduel_links_requested_and_saved_latest_only(tmp_path, monkeypatch):
    import csv
    odds = {**EVENT_ODDS, "bookmakers": EVENT_ODDS["bookmakers"] + [{"key": "fanduel", "markets": [
        {"key": "player_points", "last_update": "x", "outcomes": [
            {"name": "Over", "description": "Nikola Jokic", "price": -110, "point": 27.5,
             "link": "https://sportsbook.fanduel.com/addToBetslip?marketId=1&selectionId=2"},
            {"name": "Under", "description": "Nikola Jokic", "price": -110, "point": 27.5}]}]}]}
    seen = []

    def fake_get(url, params, timeout=25.0):
        if url.endswith("/events"):
            return 200, EVENTS, {"x-daily-remaining": "400", "x-requests-last": "0"}
        if url.endswith("/markets"):
            return 200, {"bookmakers": []}, {"x-daily-remaining": "400", "x-requests-last": "1"}
        seen.append(params.get("includeBookIds"))
        return 200, odds, {"x-daily-remaining": "396", "x-requests-last": "1"}
    monkeypatch.setattr(props, "_get", fake_get)
    props.run(tmp_path, [("ODDS_API_KEY", "k")], NOW)
    assert seen == ["true"]
    rows = list(csv.DictReader((tmp_path / "prop_links.csv").open()))
    assert len(rows) == 1 and rows[0]["book"] == "fanduel" and rows[0]["side"] == "Over"   # only linked FanDuel outcomes
    # a later pull for the same game replaces its rows; a game that has tipped is dropped
    props.save_links(tmp_path, "soon", props.parse_event_links(odds, "t2", "pregame"), NOW)
    assert len(list(csv.DictReader((tmp_path / "prop_links.csv").open()))) == 1


def test_propline_keeps_main_lines_and_builds_slip_links():
    from nba_tracker.propline import normalize
    fd = {"name": "Over", "description": "A", "price": -110, "point": 10.5, "book_market_id": "42.1",
          "book_outcome_id": "742.9:777"}
    dk = {**fd, "book_market_id": None, "book_outcome_id": "0QA1#2_13L4Q1-5Q20"}
    market = lambda o, **kw: {"key": "player_points", "line_type": "main", "outcomes": [o], **kw}
    ev = normalize({"commence_time": "2026-12-25T17:10:00+00:00", "bookmakers": [
        {"key": "fanduel", "markets": [market(fd), market(fd, line_type="milestone"), market(fd, line_type="alternate"),
                                       market(fd, team="Knicks"), market(fd, suspended_at="x")]},
        {"key": "draftkings", "markets": [market(dk)]}]})
    assert ev["commence_time"] == "2026-12-25T17:10:00Z"
    f, d = (b["markets"] for b in ev["bookmakers"])
    assert len(f) == 1 and f[0]["outcomes"][0]["link"] == \
        "https://sportsbook.fanduel.com/addToBetslip?marketId=42.1&selectionId=777"
    assert d[0]["outcomes"][0]["link"] == "https://sportsbook.draftkings.com/?outcomes=0QA1%232_13L4Q1-5Q20"
    assert normalize(None) is None


def test_book_nicknames_match_espn_and_combos_are_pulled():
    from nba_tracker.build import norm_name
    for book, espn in [("Cam Johnson", "Cameron Johnson"), ("Carlton Carrington", "Bub Carrington"),
                       ("Herb Jones", "Herbert Jones"), ("Ron Holland", "Ronald Holland II")]:
        assert norm_name(book) == norm_name(espn)
    assert "player_points_rebounds_assists" in props.CORE and len(props.CORE) == 8
