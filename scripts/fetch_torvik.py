#!/usr/bin/env python3
"""Fetch today's Barttorvik team ratings from a machine Barttorvik doesn't block (e.g. a home Mac) and push the file.

GitHub's runners get 403 from barttorvik.com. cbb_tracker.torvik.run() skips its own fetch when data/cbb/torvik/<ET date>.csv
already exists, so committing that file is enough. Schedule this after 9 AM Eastern (e.g. cron: 15 9 * * *), from a clone of the repo.

    python3 scripts/fetch_torvik.py          # fetch, validate, commit, push
    python3 scripts/fetch_torvik.py --no-push
"""
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cbb_tracker import torvik  # noqa: E402


def main() -> int:
    now = datetime.now(ZoneInfo("America/New_York"))
    path = ROOT / "data" / "cbb" / "torvik" / f"{now.date().isoformat()}.csv"
    if path.exists():
        print(f"{path.name} already saved")
        return 0
    text = torvik.fetch_text(torvik.URL.format(year=torvik.season_year(now.date())))
    n = len(torvik.parse(text))
    if n < 100:
        print(f"bad file: only {n} teams parsed; not saving", file=sys.stderr)
        return 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(f"saved {n} teams to {path.name}")
    if "--no-push" in sys.argv:
        return 0
    git = ["git", "-C", str(ROOT)]
    subprocess.run(git + ["add", str(path)], check=True)
    subprocess.run(git + ["commit", "-q", "-m", f"data: barttorvik ratings {now.date().isoformat()}"], check=True)
    for _ in range(3):
        if subprocess.run(git + ["pull", "-q", "--rebase", "origin", "main"]).returncode == 0 and \
           subprocess.run(git + ["push", "-q", "origin", "HEAD:main"]).returncode == 0:
            return 0
    print("push failed", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
