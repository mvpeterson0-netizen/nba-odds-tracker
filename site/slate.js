"use strict";
// College Slate (#/cbb/board) and matchup page (#/cbb/game/<id>): games first, spreads and totals. Look: stage.css.
// Reads cbb.json (games, game_lines) and cbb_teams.json (teams, previews = model line per unplayed game, matchups = graded lines).
(function () {
  const S = { f: "all", sort: "time", ball: "away" };
  const MIN = "\u2212", P4 = ["ACC", "Big 12", "Big Ten", "SEC"];
  const TD = () => D.cbb_teams || {};
  const f1 = (v) => (v == null ? "—" : Number(v).toFixed(1));
  const sg = (v) => (v > 0 ? "+" : v < 0 ? MIN : "") + n1(Math.abs(v));
  const teamOf = (ab) => { const d = TD(); if (!d._by) d._by = Object.fromEntries((d.teams || []).map((t) => [t.abbr, t])); return d._by[ab]; };
  const graded = (gid) => { const d = TD(); if (!d._m) d._m = Object.fromEntries((d.matchups || []).map((m) => [m.gid, m])); return d._m[gid]; };
  const proj = (gid) => (TD().previews || {})[gid];
  // Market line: Dime's own capture, else ESPN's early DraftKings line (unplayed games only).
  function market(gid) {
    const l = (PX().game_lines || {})[gid], g = gameOf(gid);
    if (l && (l.sp != null || l.tot != null)) return l;
    return g.early && !g.final && g.state !== "in" ? { ...g.early, early: true } : {};
  }
  const fav = (g, sp) => (sp == null ? "" : Math.abs(sp) < 0.05 ? "PK" : `${esc(sp < 0 ? g.home : g.away)} ${MIN}${n1(Math.abs(sp))}`);
  // School name ("Florida"); older games don't carry it, so look it up from any game that does.
  function school(g, s) {
    const c = PX();
    if (!c._loc) { c._loc = {}; for (const x of Object.values(c.games)) { if (x.hloc) c._loc[x.home] = x.hloc; if (x.aloc) c._loc[x.away] = x.aloc; } }
    const ab = s === "h" ? g.home : g.away;
    return c._loc[ab] || ab;
  }
  // Team color, darkened when it is too light for white text.
  function color(ab) {
    const c = teamGlow(ab) || "#3a3f4a", [r, gr, b] = [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16) / 255);
    const lum = 0.2126 * r ** 2.2 + 0.7152 * gr ** 2.2 + 0.0722 * b ** 2.2;
    return lum > 0.22 ? `color-mix(in srgb, ${c} ${Math.round(100 * (0.22 / lum) ** 0.4545)}%, #000)` : c;
  }
  const sides = (g) => [["a", g.away, g.ar, g.arec, g.as], ["h", g.home, g.hr, g.hrec, g.hs]];
  const started = (g) => g.final || g.state === "in";
  const when = (g) => (g.final ? "Final" : g.state === "in" ? `<span class="live">● ${esc(g.status || "Live")}</span>` : esc(new Date(g.start).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })));

  // ---------- crowd signs: one true fact per team ----------
  function sign(g, s) {
    const ab = s === "h" ? g.home : g.away, t = teamOf(ab) || {}, tv = t.tv || {}, rec = s === "h" ? g.hhr : g.aar, [w, l] = String(rec || "").split("-").map(Number);
    const c = [];
    if (!g.neu && w >= 5 && l === 0) c.push([1, `${w}–0 ${s === "h" ? "AT HOME" : "ON THE ROAD"}`]);
    if (tv.adjoe_rk <= 25) c.push([tv.adjoe_rk, `#${tv.adjoe_rk} OFFENSE`]);
    if (tv.adjde_rk <= 25) c.push([tv.adjde_rk, `#${tv.adjde_rk} DEFENSE`]);
    if (tv.adjt_rk <= 15) c.push([tv.adjt_rk + 10, `#${tv.adjt_rk} IN PACE`]);
    if (t.ats && t.ats[0] + t.ats[1] >= 8 && t.ats[0] / (t.ats[0] + t.ats[1]) >= 0.62) c.push([12, `${t.ats[0]}–${t.ats[1]} V SPREAD`]);
    c.sort((a, b) => a[0] - b[0]);
    return c.length ? c[0][1] : "";
  }
  const twoLine = (x) => { const i = x.indexOf(" "); return i < 0 ? esc(x) : `${esc(x.slice(0, i))}<br>${esc(x.slice(i + 1))}`; };
  function hero(gid, tag) {
    const g = gameOf(gid), m = market(gid);
    const big = ([s, ab, rk, rec]) => `<div class="st-big ${s}">${esc(ab)}<small>${[rk ? `#${rk}` : "", esc(rec || "")].filter(Boolean).join(" · ")}</small></div>`;
    const mid = m.sp != null || m.tot != null ? [fav(g, m.sp), m.tot != null ? `O/U ${n1(m.tot)}` : ""].filter(Boolean).join("<br>") : "NO LINE<br>YET";
    const sa = sign(g, "a"), sh = sign(g, "h");
    return `<div class="st-hero" style="--ac:${color(g.away)};--hc:${color(g.home)}"><span class="st-tag">${tag}</span>${sides(g).map(big).join("")}
      ${sa ? `<span class="st-sign a">${twoLine(sa)}</span>` : ""}${started(g) ? `<b class="st-pts a${g.final && g.as < g.hs ? " lo" : ""}">${g.as ?? ""}</b><b class="st-pts h${g.final && g.hs < g.as ? " lo" : ""}">${g.hs ?? ""}</b>` : `<span class="st-sign m">${mid}</span>`}${sh ? `<span class="st-sign h">${twoLine(sh)}</span>` : ""}</div>`;
  }

  // ---------- bets: each side of the spread and total at the better of FanDuel and DraftKings ----------
  const BN = { fanduel: "FanDuel", draftkings: "DraftKings" };
  const BETS = { sp: [["a", 1], ["h", 1]], tot: [["o", -1], ["u", 1]] };                     // side, and whether a higher number is better for it
  const bets = (gid) => { const g = gameOf(gid); return started(g) || !g.start || new Date(g.start) <= new Date() ? {} : (PX().game_bets || {})[gid] || {}; };
  const canBet = (gid, mk) => Object.values(bets(gid)).some((b) => BETS[mk].some(([s]) => b[s] && b[s].url));
  // Books offering a side, best first: better number, then better price. [book, {pt, price, url}]
  const ranked = (gid, s, hi) => SLIP_BOOKS.filter(([b]) => (bets(gid)[b] || {})[s]).map(([b, , ok]) => { const x = bets(gid)[b][s]; return [b, { ...x, url: ok.test(x.url || "") ? x.url : null }]; })
    .sort(([, x], [, y]) => hi * (y.pt - x.pt) || y.price - x.price);
  function betRows(gid, mk) {
    const g = gameOf(gid), num = (x) => (mk === "tot" ? n1(x.pt) : x.pt === 0 ? "PK" : sg(x.pt));
    const name = { a: esc(g.away), h: esc(g.home), o: "Over", u: "Under" };
    return BETS[mk].map(([s, hi]) => {
      const r = ranked(gid, s, hi);
      if (!r.length) return "";
      const [x, y] = [r[0][1], r[1] && r[1][1]];
      const why = !y ? "only book" : x.pt !== y.pt ? (y.price > x.price ? "better number, lower payout" : "better number") : x.price !== y.price ? "better price" : "same at both";
      const btn = ([b, v], best) => { const t = `<b>${best ? name[s] + " " : ""}${num(v)} <i>${am(v.price)}</i></b><small>${BN[b]}${best ? ` · ${why}` : ""}${v.url ? " ↗" : " · no link"}</small>`;
        return v.url ? `<a class="bt-b${best ? " best" : ""}" href="${esc(v.url)}" target="_blank" rel="noopener" aria-label="${name[s]} ${num(v)} ${am(v.price)}, open ${BN[b]} slip">${t}</a>` : `<span class="bt-b off">${t}</span>`; };
      return `<div class="bt-r${y ? "" : " one"}">${r.map((v, i) => btn(v, i === 0)).join("")}</div>`;
    }).join("");
  }
  const betNote = (gid) => { const c = Object.values(bets(gid)).map((b) => b.cap).sort(); return `<p class="sl-note">Prices as of ${esc(fmtTime(c[0]))}. Each button opens that book with the bet on the slip, at its current line. If DraftKings has moved its line, the bet may not load.</p>`; };

  // ---------- Slate ----------
  function gameOfDay(gids) {
    const v = (id) => { const g = gameOf(id); return (g.ar || 40) + (g.hr || 40); };
    const best = [...gids].sort((a, b) => v(a) - v(b) || String(gameOf(a).start).localeCompare(String(gameOf(b).start)))[0];
    return best && v(best) < 80 ? best : null;
  }
  const gap = (id) => { const g = gameOf(id), m = market(id), p = proj(id); return started(g) || !p || m.sp == null ? null : Math.abs(p.margin + m.sp); };
  const SORTS = {
    time: ["Tip time", (a, b) => String(gameOf(a).start).localeCompare(String(gameOf(b).start))],
    close: ["Closest", (a, b) => { const v = (i) => { const sp = market(i).sp, p = proj(i); return sp != null ? Math.abs(sp) : p ? Math.abs(p.margin) : 999; }; return v(a) - v(b); }],
    gap: ["Model v market", (a, b) => (gap(b) ?? -1) - (gap(a) ?? -1)],
  };
  function row(gid) {
    const g = gameOf(gid), m = market(gid), p = started(g) ? null : proj(gid), r = g.final ? graded(gid) || {} : {};
    const team = ([s, ab, rk, rec, pts]) => `<span class="sl-t"><i class="sl-d" style="--glow:${teamGlow(ab) || "var(--muted)"}"></i>${rk ? `<small>${rk}</small>` : ""}<b>${esc(school(g, s))}</b>${started(g) ? `<em>${pts ?? ""}</em>` : `<small>${esc(rec || "")}</small>`}</span>`;
    const cov = r.ats ? (r.ats === "push" ? "push" : `${esc(r.ats === "home" ? g.home : g.away)} covered`) : "";
    const open = (mk) => S.bet === `${gid}|${mk}`;
    const cell = (mk, top, sub) => { const t = `<b class="${top ? "" : "off"}">${top || "—"}</b>${sub}`;
      return canBet(gid, mk) ? `<button class="sl-c bet${open(mk) ? " on" : ""}" data-bet="${esc(gid)}|${mk}" aria-expanded="${open(mk)}" aria-label="Bet the ${mk === "sp" ? "spread" : "total"}, ${esc(gLabel(gid))}">${t}</button>` : `<span class="sl-c">${t}</span>`; };
    const panel = ["sp", "tot"].filter((mk) => open(mk) && canBet(gid, mk)).map((mk) => `<div class="sl-panel">${betRows(gid, mk)}${betNote(gid)}</div>`).join("");
    return `<div class="sl-g"><a class="sl-main" href="${R(`game/${encodeURIComponent(gid)}`)}">${sides(g).map(team).join("")}<span class="sl-w">${[when(g), started(g) ? "" : esc(g.tv || ""), g.neu ? "neutral site" : "", p ? `pace ${Math.round(p.poss)}` : "", market(gid).early ? "early line" : ""].filter(Boolean).join(" · ")}</span></a>` +
      cell("sp", fav(g, m.sp), p ? `<small>model</small><small>${fav(g, -p.margin)}</small>` : `<small>${cov}</small>`) +
      cell("tot", m.tot != null ? n1(m.tot) : "", p ? `<small>model</small><small>${f1(p.total)}</small>` : `<small>${r.ou ? esc(r.ou) : ""}</small>`) + panel + `</div>`;
  }
  function view() {
    if (!PX()) return `<p class="muted pad">No college data yet.</p>`;
    const date = dayET(P.day), all = Object.keys(PX().games).filter((id) => gameOf(id).date === date && gameOf(id).home);
    const confs = P4.filter((c) => all.some((id) => [gameOf(id).hc, gameOf(id).ac].includes(c)));
    const F = [["all", `All ${all.length}`], ["top", "Top 25"], ...confs.map((c) => [c, c])];
    if (!F.some(([k]) => k === S.f)) S.f = "all";
    const gids = all.filter((id) => { const g = gameOf(id); return S.f === "all" || (S.f === "top" ? g.hr || g.ar : [g.hc, g.ac].includes(S.f)); }).sort((a, b) => SORTS[S.sort][1](a, b) || SORTS.time[1](a, b));
    let h = `<div class="slate"><div class="dayseg">${DAYS.map(([o, l]) => `<button data-pday="${o}" class="${P.day === o ? "on" : ""}">${l}<span>${fmtDate(dayET(o))}</span></button>`).join("")}</div>`;
    if (!all.length) {
      const next = DAYS.find(([o]) => o > P.day && Object.values(PX().games).some((g) => g.date === dayET(o)));
      return h + `<div class="sl-none"><b>No Power 4 games ${fmtDate(date)}</b>${next ? `<button data-pday="${next[0]}">See ${next[1].toLowerCase()}'s games</button>` : ""}</div></div>`;
    }
    h += `<div class="sl-chips">${F.map(([k, l]) => `<button data-sf="${esc(k)}" class="${S.f === k ? "on" : ""}">${esc(l)}</button>`).join("")}</div>`;
    const top = gameOfDay(gids);
    if (top) h += `<a class="st-link" href="${R(`game/${encodeURIComponent(top)}`)}" aria-label="Open ${esc(gLabel(top))}">${hero(top, "GAME OF THE DAY")}</a>`;
    h += `<div class="sl-sort" role="group" aria-label="Sort games">${Object.entries(SORTS).map(([k, [l]]) => `<button data-ss="${k}" class="${S.sort === k ? "on" : ""}">${l}</button>`).join("")}</div>
      <div class="sl-cols"><span>${gids.length} game${gids.length === 1 ? "" : "s"}</span><span>Spread</span><span>Total</span></div><div class="sl-list">${gids.map(row).join("")}</div>`;
    const un = gids.filter((id) => !started(gameOf(id))), early = un.some((id) => market(id).early), none = un.some((id) => market(id).sp == null && market(id).tot == null);
    if (un.some((id) => canBet(id, "sp") || canBet(id, "tot"))) h += `<p class="sl-note">Tap an outlined spread or total to bet it at the better of FanDuel and DraftKings.</p>`;
    if (none || early) h += `<p class="sl-note">${none ? "Lines are pulled at 8 AM Central on game day, then refreshed until tip. " : ""}${early ? "Early lines are DraftKings' numbers from ESPN and are not graded. " : ""}The model is experimental, not a pick.</p>`;
    return h + `</div>`;
  }

  // ---------- matchup page ----------
  // label, offense stat, defense stat, higher is better for the offense / for the defense
  const FF = [["Shooting", "efg", "d_efg", 1, 0, "eFG%"], ["Turnovers", "tov", "d_tov", 0, 1, "per 100 plays"], ["Rebounding", "orb", "drb", 1, 1, "off. / def. rebound %"], ["Free throws", "ftr", "d_ftr", 1, 0, "FTA per 100 FGA"]];
  const MING = 3;                                                     // fewer tracked games than this: no rank
  const p4s = () => { const d = TD(); return (d._p4 = d._p4 || (d.teams || []).filter((t) => P4.includes(t.conf) && t.season && t.season.g >= MING)); };
  const rank = (t, k, hi) => { const v = t && t.season && t.season.g >= MING ? t.season[k] : null; return v == null ? null : 1 + p4s().filter((x) => x !== t && x.season[k] != null && (hi ? x.season[k] > v : x.season[k] < v)).length; };
  function bar(l, ra, rb, n, va, vb, ca, cb) {
    const w = (r) => (r == null ? 0 : Math.max(4, 100 * (1 - (Math.min(r, n) - 1) / n)));
    const win = ra != null && rb != null && ra !== rb ? (ra < rb ? "a" : "b") : "";
    return `<div class="mu-f"><b class="${win === "a" ? "win" : ""}">${ra ?? "—"}</b><i class="l" style="--w:${w(ra)}%;--c:${ca}"></i><span>${l}<small>${f1(va)} v ${f1(vb)}</small></span><i style="--w:${w(rb)}%;--c:${cb}"></i><b class="${win === "b" ? "win" : ""}">${rb ?? "—"}</b></div>`;
  }
  // A team's finished games with a line, oldest first: points above or below the spread.
  function atsLog(ab, before) {
    return (TD().matchups || []).filter((m) => m.final && m.hs != null && m.sp != null && (m.home === ab || m.away === ab) && m.start < before)
      .map((m) => { const h = m.home === ab, d = m.hs - m.as + m.sp; return { opp: h ? m.away : m.home, at: !h && !m.neu, d: h ? d : -d }; });
  }
  function moveHtml(g, m) {
    if (!m.am || (m.am.sp == null && m.am.tot == null)) return "";
    const one = (l, a, b) => (a && b ? `<div><small>${l}</small><b>${a} <i>→</i> ${b}</b></div>` : "");
    return `<h3 class="st-h">Line movement <small>8 AM to latest</small></h3><div class="mu-mv">${one("Spread", fav(g, m.am.sp), fav(g, m.sp))}${one("Total", m.am.tot != null && n1(m.am.tot), m.tot != null && n1(m.tot))}</div>`;
  }
  function game(arg) {
    const gid = decodeURIComponent(arg || ""), g = PX() && PX().games[gid];
    if (!g || !g.home) return `<p class="pad">That game isn't loaded. <a href="${R("board")}">Back to the slate</a></p>`;
    const m = market(gid), p = started(g) ? null : proj(gid), a = teamOf(g.away) || {}, h = teamOf(g.home) || {}, r = graded(gid) || {};
    const tag = started(g) ? (g.final ? "FINAL" : esc(g.status || "LIVE")) : [when(g), esc(g.tv || "")].filter(Boolean).join(" · ");
    let o = `<div class="matchup"><a href="${R("board")}" class="mback" id="m-back">‹ Slate</a>${hero(gid, tag)}<p class="mu-ven">${[fmtDate(g.date), esc(g.ven || ""), g.neu ? "neutral site" : ""].filter(Boolean).join(" · ")}</p>`;
    o += window.DIME_SCOUT ? window.DIME_SCOUT.links([g.away, g.home]) : "";
    const tile = (l, b, s) => `<div><small>${l}</small><b>${b}</b><em>${s}</em></div>`;
    if (p) {
      const gs = m.sp != null ? p.margin + m.sp : null, gt = m.tot != null ? p.total - m.tot : null;
      o += `<div class="mu-tiles">${tile("Model spread", fav(g, -p.margin), gs == null ? "no market line yet" : Math.abs(gs) < 0.05 ? "same as market" : `${esc(gs > 0 ? g.home : g.away)} by ${f1(Math.abs(gs))} v market`)}${tile("Model total", f1(p.total), gt == null ? "no market total yet" : Math.abs(gt) < 0.05 ? "same as market" : `${gt > 0 ? "Over" : "Under"} by ${f1(Math.abs(gt))}`)}${tile("Projected pace", f1(p.poss), a.tv && h.tv ? `${esc(g.away)} ${Math.round(a.tv.adjt)} · ${esc(g.home)} ${Math.round(h.tv.adjt)}` : "")}</div>
        <p class="sl-note">${m.early ? "Market line is an early DraftKings number from ESPN. " : ""}The model is experimental, not a pick.</p>`;
    } else if (g.final && (r.sp != null || r.tot != null)) {
      o += `<div class="mu-tiles two">${r.sp != null ? tile("Spread", fav(g, r.sp), r.ats === "push" ? "push" : r.ats ? `${esc(r.ats === "home" ? g.home : g.away)} covered` : "") : ""}${r.tot != null ? tile("Total", n1(r.tot), r.ou ? esc(r.ou[0].toUpperCase() + r.ou.slice(1)) : "") : ""}</div>`;
    }
    if (canBet(gid, "sp") || canBet(gid, "tot")) o += `<h3 class="st-h">Bet <small>best line first</small></h3><div class="mu-bet">${betRows(gid, "sp")}${betRows(gid, "tot")}</div>${betNote(gid)}`;
    const aw = S.ball === "away", off = aw ? a : h, def = aw ? h : a, oa = aw ? g.away : g.home, da = aw ? g.home : g.away, co = teamGlow(oa) || "var(--accent)", cd = teamGlow(da) || "var(--muted)";
    o += `<h3 class="st-h">Where it's won <small>rank</small></h3>
      <div class="mu-tog" role="group" aria-label="Offense shown"><button data-ball="away" class="${aw ? "on" : ""}">${esc(school(g, "a"))} ball</button><button data-ball="home" class="${aw ? "" : "on"}">${esc(school(g, "h"))} ball</button></div>
      <div class="mu-key"><span>${esc(oa)} offense</span><span>${esc(da)} defense</span></div>`;
    const ot = off.tv || {}, dt = def.tv || {};
    o += bar(window.DIME_METRICS.tag("adjoe", "AdjO v AdjD"), ot.adjoe_rk ?? null, dt.adjde_rk ?? null, (TD().torvik || {}).teams || 365, ot.adjoe, dt.adjde, co, cd);
    for (const [, k, dk, hi, dhi] of FF) o += bar(window.DIME_METRICS.tag(k), rank(off, k, hi), rank(def, dk, dhi), p4s().length, (off.season || {})[k], (def.season || {})[dk], co, cd);
    const few = [[g.away, a], [g.home, h]].filter(([, t]) => !t.season || t.season.g < 8 || !P4.includes(t.conf));
    o += `${few.length ? `<p class="sl-note">Small sample: ${few.map(([ab, t]) => `${esc(ab)} ${t.season ? t.season.g : 0} games`).join(", ")}.</p>` : ""}`;
    o += moveHtml(g, m);
    const rec = (x) => (x ? `${x[0]}–${x[1]}${x[2] ? "–" + x[2] : ""}` : "—");
    o += `<h3 class="st-h">Against the line <small>last 5: points v the spread</small></h3>`;
    for (const [ab, t] of [[g.away, a], [g.home, h]]) {
      const l5 = atsLog(ab, g.start).slice(-5);
      o += `<div class="mu-l5"><div><b>${esc(ab)}</b><small>ATS ${rec(t.ats)}</small><small>O/U ${rec(t.ou)}</small></div>${l5.map((x) => `<div class="${x.d > 0 ? "ok" : ""}"><b>${x.d > 0 ? "✓" : x.d < 0 ? "✗" : ""} ${sg(x.d)}</b><small>${x.at ? "@" : ""}${esc(x.opp)}</small></div>`).join("") || `<small class="mu-no">No games with a line yet</small>`}</div>`;
    }
    const pl = propRows(g.date).filter((x) => x.gid === gid && x.l.line != null).sort((x, y) => y.l.line - x.l.line);
    if (pl.length) o += `<h3 class="st-h">Player points</h3><div class="mu-pl">${pl.map((x) => { const q = PX().players[x.aid] || {}; return `<a href="${R(`player/${encodeURIComponent(x.aid)}`)}"><span>${esc(q.name || x.aid)} <small>${esc(q.team || "")}</small></span><b>${n1(x.l.line)}</b></a>`; }).join("")}</div>`;
    return o + `</div>`;
  }
  function bind(tab) {
    const all = (sel, fn) => document.querySelectorAll(sel).forEach((b) => b.addEventListener("click", () => { fn(b.dataset); render(); }));
    all("[data-pday]", (d) => { P.day = Number(d.pday); P.game = ""; });
    all("[data-sf]", (d) => { S.f = d.sf; });
    all("[data-ss]", (d) => { S.sort = d.ss; });
    all("[data-bet]", (d) => { S.bet = S.bet === d.bet ? null : d.bet; });
    window.DIME_METRICS.bind();
    all("[data-ball]", (d) => { S.ball = d.ball; });
    document.querySelectorAll(".sl-main, .st-link").forEach((a) => a.addEventListener("click", () => { S.y = window.scrollY; S.ball = "away"; }));
    if (tab !== "game" && S.y != null) { const y = S.y; S.y = null; setTimeout(() => window.scrollTo(0, y), 0); }     // back from a game: same spot
    const back = document.getElementById("m-back");
    if (back) back.addEventListener("click", (e) => { if (S.y != null) { e.preventDefault(); history.back(); } });
  }
  window.DIME_SLATE = { view, game, bind, hero, color, market, fav };
})();
