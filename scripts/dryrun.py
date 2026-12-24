import csv, json, os, shutil, sys
from datetime import timedelta
from pathlib import Path
sys.path.insert(0, ".")
from nba_tracker import props, odds, build

d = Path("/tmp/dry"); shutil.copytree("data", d, dirs_exist_ok=True)
keys = props.load_keys(dict(os.environ))
code, events, h = props._get(f"{props.BASE}/events", {"apiKey": keys[0][1]})
first = min((e for e in events if props.parse_iso(e["commence_time"]) > props.utcnow()), key=lambda e: e["commence_time"])
now = props.parse_iso(first["commence_time"]) - timedelta(minutes=60)
out = {"events_http": code, "props": props.run(d, keys, now)}
raw, quota = odds.fetch_odds(keys[0][1], links=True)
out["lines"] = {"quota": quota, "rows": len(odds.parse_odds(raw)), "links": len(odds.parse_links(raw, props.iso(props.utcnow()))),
                "books": sorted({r["book"] for r in odds.parse_odds(raw)})}
site = build.build(d)
out["links"] = {a: m for a, m in list(site["links"].items())[:2]}
out["players_with_links"] = len(site["links"])
out["unmatched"] = site.get("unmatched")
new = [r for r in csv.DictReader((d / "prop_captures.csv").open()) if r["event_id"] == first["id"]]
out["captured"] = {"rows": len(new), "books": sorted({r["book"] for r in new}), "markets": sorted({r["market"] for r in new}),
                   "sample": new[:2]}
dupes = len(new) - len({(r["book"], r["market"], r["player"], r["side"]) for r in new})
out["duplicate_rows"] = dupes
Path("data/dryrun.json").write_text(json.dumps(out, indent=1, default=str))
