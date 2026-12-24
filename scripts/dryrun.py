import csv, json, os, shutil, tempfile
from collections import Counter
from datetime import timedelta
from pathlib import Path
from nba_tracker import props, build
tmp = Path(tempfile.mkdtemp()) / "data"; shutil.copytree("data", tmp)
keys = props.load_keys(os.environ)
code, events, _ = props._get(f"{props.BASE}/events", {"apiKey": keys[0][1]})
now = min(props.parse_iso(e["commence_time"]) for e in events if props.parse_iso(e["commence_time"]) > props.utcnow()) - timedelta(minutes=60)
before = len(props._read_csv(tmp / "prop_captures.csv"))
s = props.run(tmp, keys, now)
new = props._read_csv(tmp / "prop_captures.csv")[before:]
links = props._read_csv(tmp / "prop_links.csv")
d = build.build(tmp, now)
ids = {r["event_id"] for r in new}
future = {g for g, v in d["games"].items() if str(v.get("start", ""))[:10] >= now.date().isoformat()}
combos = Counter("est" if ms[m].get("est") else "real" for by in d["lines"].values() for g, ms in by.items() if g in future for m in build.COMBO_PARTS if m in ms)
rep = {"status": s["status"], "pulled": s["pulled"], "errors": s["errors"], "rows": Counter(f'{r["book"]}|{r["market"]}' for r in new),
       "link_markets": Counter(r.get("market") for r in links),
       "combos": combos, "built_links": len(d["links"]), "unmatched": d["unmatched"]}
Path("data_dryrun.json").write_text(json.dumps(rep, indent=1))
