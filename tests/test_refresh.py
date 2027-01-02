from datetime import datetime, timedelta, timezone

from nba_tracker import props, refresh

NOW = datetime(2026, 12, 25, 16, 0, tzinfo=timezone.utc)      # 10 AM Central
EVENT = {"id": "g1", "commence_time": "2026-12-25T23:00:00Z", "home_team": "H", "away_team": "A"}


def _odds(point):
    return {**EVENT, "bookmakers": [{"key": "draftkings", "markets": [{"key": "player_points", "outcomes": [
        {"name": "Over", "description": "P One", "price": -110, "point": point},
        {"name": "Under", "description": "P One", "price": -110, "point": point}]}]}]}


def test_refresh_keeps_only_changes_and_never_touches_the_record(tmp_path, monkeypatch):
    point = {"v": 20.5}

    def fake_get(url, params, timeout=25.0):
        body = [_odds(point["v"])] if "player_points" in params["markets"] else []
        return 200, body, {"x-daily-remaining": "900"}

    monkeypatch.setattr(props, "_get", fake_get)
    moves = tmp_path / "refresh" / "moves"
    for i, v in enumerate((20.5, 20.5, 21.5)):
        now = NOW + timedelta(minutes=30 * i)
        point["v"] = v
        props.save_events(tmp_path, [EVENT], now)
        refresh.run(tmp_path, [("PROPLINE_API_KEY", "k")], now)
    rows = refresh.upcoming_rows(moves, NOW)
    assert [r["point"] for r in rows] == ["20.5", "20.5", "21.5", "21.5"]      # first look, then the move
    assert not (tmp_path / "prop_captures.csv").exists()
    assert refresh.upcoming_rows(moves, NOW + timedelta(hours=8)) == []          # tipped: scheduled pulls only


def test_interval_stretches_when_requests_are_short():
    starts = [NOW + timedelta(hours=8)] * 10                                      # 10 games, 16 runs each before the reset
    assert refresh.step_for(starts, 1000, NOW)[0] == 1
    step, used = refresh.step_for(starts, 40, NOW)
    assert step == 4 and used <= 40
    assert refresh.step_for(starts, 0, NOW) == (0, 0)


def test_nothing_before_the_morning_pull_time():
    early = datetime(2026, 12, 25, 12, 30, tzinfo=timezone.utc)                   # 6:30 AM Central
    assert refresh.slate([EVENT], early, props.NBA_MORNING_AT) == []
