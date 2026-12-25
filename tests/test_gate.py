from datetime import datetime, timedelta

from nba_tracker import gate


def _runs(day_start):
    """Run times over 24 hours with a trigger every 5 minutes."""
    last, out = None, []
    for i in range(288):
        now = day_start + timedelta(minutes=5 * i)
        if gate.should_run(last, now):
            last = now.isoformat()
            out.append(now.astimezone(gate.CENTRAL).strftime("%H:%M"))
    return out


def test_schedule_over_one_day():
    want = [f"{h:02d}:00" for h in range(6, 14)]
    want += [f"{h:02d}:{m}" for h in range(14, 23) for m in ("00", "30")]
    want += ["23:00", "02:00", "05:00"]
    for month in (12, 6):                                                # standard and daylight time
        assert _runs(datetime(2026, month, 25, 6, 0, tzinfo=gate.CENTRAL)) == want


def test_no_record_means_run():
    now = datetime(2026, 12, 25, 12, 0, tzinfo=gate.CENTRAL)
    assert gate.should_run(None, now) and gate.should_run("junk", now)
