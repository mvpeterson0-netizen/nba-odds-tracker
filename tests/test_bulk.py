import json
from datetime import date, datetime, timedelta, timezone

from cbb_tracker import props as cbb
from nba_tracker import bulk, props, refresh

NOW = datetime(2026, 12, 25, 16, 0, tzinfo=timezone.utc)      # 10 AM Central
KEYS = [("PROPLINE_API_KEY", "k")]


def event(i, at="2026-12-25T23:00:00Z"):
    return {"id": f"g{i}", "commence_time": at, "home_team": f"H{i}", "away_team": f"A{i}"}


def priced(ev, market="player_points"):
    return {**ev, "bookmakers": [{"key": "fanduel", "markets": [{"key": market, "outcomes": [
        {"name": s, "description": "P One", "price": -110, "point": 20.5} for s in ("Over", "Under")]}]}]}


def feed(monkeypatch, nba, odds_code=200):
    calls = []

    def fake_get(url, params, timeout=25.0):
        calls.append(url.split("/sports/")[1])
        bulk.count()
        hdr = {"x-daily-remaining": "900"}
        if url.endswith("/events"):
            return 200, nba if "nba" in url else [], hdr
        if "/events/" in url:
            return 200, priced(next(e for e in nba if f"/{e['id']}/" in url)), hdr
        return odds_code, [priced(e) for e in nba] if odds_code == 200 else None, hdr

    monkeypatch.setattr(props, "_get", fake_get)
    return calls


def test_a_ten_game_slate_costs_one_request_and_refresh_reuses_it(tmp_path, monkeypatch):
    monkeypatch.setenv("DIME_BULK_CACHE", str(tmp_path / "shared"))
    slate = [event(i) for i in range(10)]
    calls = feed(monkeypatch, slate)
    s = props.run(tmp_path, KEYS, NOW)
    assert len(s["pulled"]) == 10 and {p["status"] for p in s["pulled"]} == {"ok"}
    assert calls == ["basketball_nba/events", "basketball_nba/odds"]
    log = props._read_csv(tmp_path / "pull_log.csv")
    assert [r["credits_last"] for r in log] == ["1"] + ["0"] * 9
    later = NOW + timedelta(minutes=30)
    calls.clear()
    props.save_events(tmp_path, slate, later)
    refresh.run(tmp_path, KEYS, later)
    assert calls == ["basketball_nba/odds"]                     # NBA game lines only: the props answer is shared


def test_shared_answer_expires_and_must_match(tmp_path, monkeypatch):
    monkeypatch.setenv("DIME_BULK_CACHE", str(tmp_path))
    f = tmp_path / "basketball_nba.json"
    at = lambda m: (datetime.now(timezone.utc) - timedelta(minutes=m)).isoformat()
    new = lambda: bulk.Bulk(props.BASE, ["a"], ["b"], None).events
    f.write_text(json.dumps({"at": at(1), "markets": ["a"], "books": ["b"], "events": [1]}))
    assert new() == [1]
    f.write_text(json.dumps({"at": at(6), "markets": ["a"], "books": ["b"], "events": [1]}))
    assert new() is None
    f.write_text(json.dumps({"at": at(1), "markets": ["other"], "books": ["b"], "events": [1]}))
    assert new() is None
    f.write_text("broken")
    assert new() is None


def test_graded_pull_falls_back_to_single_games_when_the_one_request_fails(tmp_path, monkeypatch):
    calls = feed(monkeypatch, [event(1), event(2)], odds_code=500)
    s = props.run(tmp_path, KEYS, NOW)
    assert {p["status"] for p in s["pulled"]} == {"ok"}
    assert calls == ["basketball_nba/events", "basketball_nba/odds", "basketball_nba/odds",       # with and without book ids
                     "basketball_nba/events/g1/odds", "basketball_nba/events/g2/odds"]


def test_cap_stops_optional_pulls_but_never_the_graded_one(tmp_path, monkeypatch):
    bulk.count(bulk.DAILY_CAP)
    assert bulk.allowed(900) == 0
    calls = feed(monkeypatch, [event(1, "2026-12-25T16:45:00Z"), event(2)])
    s = props.run(tmp_path, KEYS, NOW)
    assert {(p["type"], p["status"]) for p in s["pulled"]} == {("pregame", "ok"), ("morning", "skipped")}
    calls.clear()
    refresh.run(tmp_path, KEYS, NOW)
    assert calls == [] and not cbb.credits_ok(900, NOW, "morning")


def test_count_starts_over_each_day(monkeypatch):
    bulk.count(5)
    assert bulk.used() == 5
    monkeypatch.setattr(bulk, "_today", lambda: str(date(2030, 1, 1)))
    assert bulk.used() == 0
