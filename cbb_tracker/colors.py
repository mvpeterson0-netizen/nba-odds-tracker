"""Team colors for the college pages: one glow color per team, picked the way Stix's college football side picks it.

data/cbb/team_colors.json   {"fetched": date, "teams": {ESPN team id: [main, alternate]}} for every Division I team, from ESPN's
                            team list; refreshed every REFRESH_DAYS. ESPN uses the same school ids for football and basketball.
P4 below is Stix's table (copied from ESPN on 2026-12-24), used until the first fetch and for any team ESPN leaves out.
School colors as ESPN lists them; not checked against brand guides.
"""

from __future__ import annotations

import colorsys
import json
import logging
import re
from datetime import date, datetime
from pathlib import Path
from typing import Callable

from . import espn

log = logging.getLogger(__name__)
REFRESH_DAYS = 30
HEX = re.compile(r"[0-9a-f]{6}")
P4 = {i: c.split(",") for i, c in (x.split(":") for x in (
    "333:9e1b32,ffffff;12:cc0033,003366;9:ffc627,8c1d40;8:a32136,ffffff;2:002b5c,f26522;239:154734,ffb81c;"
    "103:8c2232,dbcca6;252:0047ba,002e5d;25:041e42,ffc72c;2132:000000,e00122;228:f56600,ffffff;38:cfb87c,000000;"
    "150:00539b,ffffff;57:0021a5,fa4616;52:782f40,ceb888;61:ba0c2f,2c2a29;59:b3a369,ffffff;248:c8102e,ffffff;"
    "356:ff5f05,13294b;84:970310,ffffff;2294:231f20,fcd116;66:ae192d,ffc72a;2305:0051ba,e8000d;2306:330a57,e2e3e4;"
    "96:0033a0,ffffff;97:c9001f,ffffff;99:461d76,fdd023;120:ce1126,ffffff;2390:f47423,035131;130:00274c,ffcb05;"
    "127:173f35,ffffff;135:5e0a2f,fab41c;344:5d1725,c1c6c8;142:f1b82d,000000;152:cc0000,ffffff;158:e31937,ffffff;"
    "153:7bafd4,13294b;77:492f92,ffffff;87:062340,c99700;194:ba0c2f,a8adb4;201:990000,ffffff;197:fe5c00,000000;"
    "145:13294b,cf142b;2483:00934b,fff41b;213:061440,ffffff;221:003594,ffb81c;2509:ceb888,000000;164:ce0e2d,ffffff;"
    "2567:a80000,0033a1;2579:73000a,000000;24:8c1515,ffffff;183:000e54,ff431b;2628:4d1979,ffffff;2633:ff8200,ffffff;"
    "251:af5c37,ffffff;245:500000,ffffff;2641:da291c,000000;2116:000000,b4a169;26:2774ae,f2a900;30:9d2235,ffc72c;"
    "254:be0000,ffffff;238:000000,cfae70;258:232d4b,f84c1e;259:6a2c3e,cf4520;154:ceb888,2c2a29;264:33006f,e8d3a2;"
    "277:eaaa00,002855;275:a00000,ffffff"
).split(";"))}


def parse(raw: dict) -> dict[str, list[str]]:
    out = {}
    for sport in (raw or {}).get("sports") or []:
        for lg in sport.get("leagues") or []:
            for row in lg.get("teams") or []:
                t = row.get("team") or {}
                cols = [str(c).lower() for c in (t.get("color"), t.get("alternateColor")) if c and HEX.fullmatch(str(c).lower())]
                if t.get("id") and cols:
                    out[str(t["id"])] = cols
    return out


def _load(data_dir: Path) -> dict:
    try:
        return json.loads((data_dir / "team_colors.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def fetch_teams() -> dict:
    data, _ = espn.get_json(f"{espn.SITE}/teams", {"groups": espn.ALL_D1, "limit": 400})
    return data


def run(data_dir: Path, now: datetime, fetch: Callable[[], dict] | None = None) -> dict:
    have, today = _load(data_dir), now.date()
    if have.get("teams") and (today - date.fromisoformat(have["fetched"])).days < REFRESH_DAYS:
        return {"status": "have", "teams": len(have["teams"])}
    teams = parse((fetch or fetch_teams)())
    if len(teams) < 100:                        # an error page or a changed feed: keep what we have
        return {"status": "bad_file", "teams": len(teams)}
    (data_dir / "team_colors.json").write_text(json.dumps({"fetched": today.isoformat(), "teams": teams}, sort_keys=True, indent=0), encoding="utf-8")
    log.info("cbb colors        %d teams", len(teams))
    return {"status": "ok", "teams": len(teams)}


def _hls(hex_: str) -> tuple[float, float, float]:
    return colorsys.rgb_to_hls(*(int(hex_[i:i + 2], 16) / 255 for i in (0, 2, 4)))


def glow(cols: list[str]) -> str | None:
    """The main color, or the alternate when the main is too dark, light or gray to show, or else the main lightened."""
    for c in cols:
        _, l, s = _hls(c)
        if s >= 0.3 and 0.23 <= l <= 0.75:
            return "#" + c
    h, _, s = _hls(cols[0])
    return "#" + "".join(f"{round(255 * v):02x}" for v in colorsys.hls_to_rgb(h, 0.36, s)) if s else None


def glow_by_abbr(data_dir: Path, games: dict) -> dict[str, str]:
    """{team abbreviation: glow color}. An abbreviation two schools share is left out rather than colored wrong."""
    table = {**P4, **_load(data_dir).get("teams", {})}
    ids: dict[str, set] = {}
    for g in games.values():
        for side in ("home", "away"):
            if g.get(side) and g.get(f"{side}_id"):
                ids.setdefault(g[side], set()).add(str(g[f"{side}_id"]))
    out = {ab: glow(table[next(iter(s))]) for ab, s in ids.items() if len(s) == 1 and next(iter(s)) in table}
    return {ab: c for ab, c in out.items() if c}
