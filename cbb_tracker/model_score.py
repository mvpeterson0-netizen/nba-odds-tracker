"""Score logged model projections against final results, per model version.

Rules (declared 2026-12-08, before any result existed; change them only by adding a new scorecard, never to improve a record):
  - One row per game per version: the `pregame` projection if there is one, else the `morning` one.
  - Only games whose projection was logged before tip (projlog.py guarantees it) and that are now final.
  - Spread lean = the side the model likes more than the market (gap_sp > 0 is the home side). It wins if that side covers.
    Total lean = Over when gap_tot > 0, Under when < 0. Pushes are counted separately and left out of the win %.
  - Lean strength buckets are cumulative: spread leans of at least 0 (any), 2 and 4 points; total leans of at least 0, 3 and 6.
  - Accuracy: mean absolute error of the model and of the market against the actual margin and total, on the same games.
    Bias = mean of (actual - prediction); a positive spread bias means the home team did better than predicted.
  - Break-even at -110 is 52.4%. With a small number of games the interval is wide; read the interval, not the win %.
"""

from __future__ import annotations

import math
from collections import defaultdict

SPREAD_BUCKETS = (0.0, 2.0, 4.0)
TOTAL_BUCKETS = (0.0, 3.0, 6.0)


def _f(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def wilson(w: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    if n <= 0:
        return None
    p = w / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return round(100 * (c - r) / d, 1), round(100 * (c + r) / d, 1)


def primary(rows: list[dict]) -> dict[tuple[str, str], dict]:
    """(game, version) -> the pregame row, else the morning row."""
    best: dict[tuple[str, str], dict] = {}
    for r in rows:
        k = (r["game_id"], r["model_version"])
        if k not in best or (r["stage"] == "pregame" and best[k]["stage"] != "pregame"):
            best[k] = r
    return best


def _record(results: list[str]) -> dict:
    w, l, p = results.count("w"), results.count("l"), results.count("p")
    out = {"w": w, "l": l, "p": p, "pct": round(100 * w / (w + l), 1) if w + l else None}
    out["ci"] = wilson(w, w + l)
    return out


def score(rows: list[dict], games: dict) -> dict:
    by_ver: dict[str, list[tuple[dict, dict]]] = defaultdict(list)
    pending: dict[str, int] = defaultdict(int)
    first: dict[str, str] = {}
    for (gid, ver), r in primary(rows).items():
        g = games.get(gid) or {}
        first[ver] = min(first.get(ver, r["logged_at"]), r["logged_at"])
        if g.get("final") and g.get("hs") is not None and g.get("as") is not None:
            by_ver[ver].append((r, g))
        else:
            pending[ver] += 1
    out = {}
    for ver in sorted(set(by_ver) | set(pending)):
        lst = by_ver.get(ver, [])
        marg_m, marg_k, tot_m, tot_k = [], [], [], []      # (actual - prediction) for model and market
        sp_res = {t: [] for t in SPREAD_BUCKETS}
        tot_res = {t: [] for t in TOTAL_BUCKETS}
        for r, g in lst:
            margin, total = g["hs"] - g["as"], g["hs"] + g["as"]
            pm, sp, pt, tot = _f(r["proj_margin"]), _f(r["mkt_spread"]), _f(r["proj_total"]), _f(r["mkt_total"])
            if sp is not None and pm is not None:
                marg_m.append(margin - pm)
                marg_k.append(margin + sp)
                gap = _f(r["gap_sp"])
                if gap:
                    cover = margin + sp                       # >0: home covered
                    res = "p" if cover == 0 else "w" if (cover > 0) == (gap > 0) else "l"
                    for t in SPREAD_BUCKETS:
                        if abs(gap) >= t:
                            sp_res[t].append(res)
            if tot is not None and pt is not None:
                tot_m.append(total - pt)
                tot_k.append(total - tot)
                gap = _f(r["gap_tot"])
                if gap:
                    d = total - tot                           # >0: went over
                    res = "p" if d == 0 else "w" if (d > 0) == (gap > 0) else "l"
                    for t in TOTAL_BUCKETS:
                        if abs(gap) >= t:
                            tot_res[t].append(res)
        mean = lambda xs: round(sum(xs) / len(xs), 2) if xs else None            # noqa: E731
        mae = lambda xs: round(sum(abs(x) for x in xs) / len(xs), 2) if xs else None   # noqa: E731
        out[ver] = {
            "scored": len(lst), "pending": pending.get(ver, 0), "first_logged": first.get(ver),
            "spread": {"n": len(marg_m), "mae_model": mae(marg_m), "mae_market": mae(marg_k), "bias_model": mean(marg_m), "bias_market": mean(marg_k)},
            "total": {"n": len(tot_m), "mae_model": mae(tot_m), "mae_market": mae(tot_k), "bias_model": mean(tot_m), "bias_market": mean(tot_k)},
            "spread_leans": {str(t): _record(sp_res[t]) for t in SPREAD_BUCKETS},
            "total_leans": {str(t): _record(tot_res[t]) for t in TOTAL_BUCKETS},
        }
    return out
