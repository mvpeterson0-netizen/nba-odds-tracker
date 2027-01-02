"use strict";
// College Rundown (#/cbb/rundown, #/cbb/rundown/next) and team pages (#/cbb/team/<abbr>). Look: scout.css.
// Reads cbb_scout.json, written by cbb_tracker/scouting.py; this file only lays it out. Metric names and pop-ups: metrics.js.
// House style: few words, every number labeled, PPG in whole numbers, explanations only in pop-ups.
(function () {
  const S = { day: 0 }, X = () => D.cbb_scout, MT = window.DIME_METRICS;
  const has = (ab) => !!(X() && X().teams[ab]), T = (ab) => X().teams[ab] || {};
  const href = (ab) => R(`team/${encodeURIComponent(ab)}`);
  const nm = (ab) => X().names[ab] || T(ab).name || ab;
  const link = (ab, txt) => (has(ab) ? `<a href="${href(ab)}">${esc(txt || ab)}</a>` : esc(txt || ab));
  const pl = (p) => `<a href="${R(`player/${encodeURIComponent(p.id)}`)}">${esc(p.name)}</a>`;
  const w0 = (v) => (v == null ? "—" : String(Math.floor(v + 0.5))), ppg = (v) => `${w0(v)} PPG`;
  const G = (gid) => X().games[gid] || {};
  const rk = (r) => (r ? `<small>${r}</small>` : "");
  const ord = (n) => n + (n % 100 >= 11 && n % 100 <= 13 ? "th" : ["th", "st", "nd", "rd"][n % 10] || "th");
  const color = (ab) => window.DIME_SLATE.color(ab);
  const none = `<p class="pad muted">The Rundown isn't available yet. It is built on each scheduled run.</p>`;
  const join = (xs) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`);
  const inPX = (gid) => !!(PX() && PX().games[gid] && PX().games[gid].home);
  const clock = (g) => new Date(g.start).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }).replace(":00", "");
  const who = (p) => [p.pos, p.yr].filter(Boolean).map(esc).join(", ");                                     // "G, Sr"
  const rich = (t) => esc(t).replace(/\[\[(\w+)\]\]/g, (_, k) => MT.tag(k));                                  // metric names in sentences
  // One team metric: "eFG% 57.1  #10 P4"
  const scope = (x) => `#${x.r} ${x.m.startsWith("adj") ? "US" : "P4"}`;
  const met = (x) => `${MT.tag(x.m)} ${MT.fmt(x.m, x.v)} <span class="rk">${scope(x)}</span>`;
  const ids = (xs) => `<ul class="ru-id">${xs.map((x) => `<li class="${x.g > 0 ? "up" : x.g < 0 ? "dn" : ""}">${met(x)}</li>`).join("")}</ul>`;
  const beat = (k, t) => (t ? `<div class="ru-beat"><b>${k}</b><div>${t}</div></div>` : "");

  // ---------- groups: each game once, in the first one it fits, by tip time ----------
  const GROUPS = [["mine", ""], ["top", "Top 25"], ["b1g", "Big Ten"], ["b12", "Big 12"], ["rest", "Rest of the Power 4"]];
  function inGroup(gid, k) {
    const g = G(gid), c = [g.hc, g.ac];
    return k === "mine" ? X().mine.includes(g.home) || X().mine.includes(g.away) : k === "top" ? !!(g.hr || g.ar) : k === "b1g" ? c.includes("Big Ten") : k === "b12" ? c.includes("Big 12") : true;
  }
  const inMine = (r) => X().mine.findIndex((ab) => ab === G(r.gid).home || ab === G(r.gid).away);
  function sections(games, full, row, mid = "") {
    const used = new Set();
    let h = "";
    for (const [k, l] of GROUPS) {
      const gs = games.filter((r) => !used.has(r.gid) && inGroup(r.gid, k));
      gs.forEach((r) => used.add(r.gid));
      if (k === "mine") gs.sort((a, b) => G(a.gid).start.localeCompare(G(b.gid).start) || inMine(a) - inMine(b));
      if (k === "mine") h += (gs.map(full).join("") || idle()) + mid;
      else if (gs.length) h += `<details class="ru-more" ${k === "rest" ? "" : "open"}><summary>${l} <small>${gs.length} game${gs.length > 1 ? "s" : ""}</small></summary>${gs.map(row).join("")}</details>`;
    }
    return h;
  }
  function nextLine(ab) {
    const n = T(ab).next, g = n && G(n);
    if (!g) return "";
    const o = g.home === ab ? g.away : g.home;
    return `${fmtDate(g.date)}, ${clock(g)} ${g.home === ab || g.neu ? "v" : "at"} ${link(o, nm(o))}${T(o).rec ? ` (${esc(T(o).rec)})` : ""}`;
  }
  const idle = () => `<div class="ru-card">${X().mine.filter(has).map((ab) => `<p><b>${link(ab, nm(ab))}</b> off. ${nextLine(ab) ? `Next: ${nextLine(ab)}` : ""}</p>`).join("")}</div>`;

  // ---------- results ----------
  const fg = (p) => (p.fga == null ? "" : p.fgm != null ? `${p.fgm} of ${p.fga} FG` : `${p.fga} FGA`);
  const stat = (p) => [`${w0(p.pts)} PTS`, fg(p), p.reb != null ? `${p.reb} REB` : "", p.ast ? `${p.ast} AST` : ""].filter(Boolean).join(", ");
  const dv = (p) => { const d = p.avg == null ? null : Math.floor(p.pts + 0.5) - Math.floor(p.avg + 0.5); return d == null ? `<b class="nw">—<small>no avg yet</small></b>` : `<b class="${d > 0 ? "up" : ""}">${d > 0 ? "+" : d < 0 ? "\u2212" : ""}${Math.abs(d)}<small>v ${ppg(p.avg)}</small></b>`; };
  const maker = (p, team) => `<div class="ru-b">${face(p.id, p.name)}<span>${pl(p)}<small>${[team ? esc(p.team) : "", who(p)].filter(Boolean).join(" · ")}</small><small>${stat(p)}</small></span>${dv(p)}</div>`;
  const hero = (gid, tag) => (inPX(gid) ? `<a class="st-link" href="${R(`game/${encodeURIComponent(gid)}`)}">${window.DIME_SLATE.hero(gid, tag)}</a>` : "");
  const score = (gid, win, lose) => { const g = G(gid); return [win, lose].map((ab, i) => `<div class="ru-t ${i ? "l" : ""}"><i class="sl-d" style="--glow:${teamGlow(ab) || "#777"}"></i>${rk(g.home === ab ? g.hr : g.ar)}<b>${link(ab, nm(ab))}</b><em>${(g.home === ab ? g.hs : g.as) ?? ""}</em></div>`).join(""); };
  const av = (a) => (a.t === "out" ? `${pl(a)} (${esc(a.pos)}, ${ppg(a.pts)}) out` : a.t === "back" ? `${pl(a)} (${esc(a.pos)}) back after ${a.n} missed, ${w0(a.had)} PTS` : `${pl(a)} (${esc(a.pos)}) season debut, ${w0(a.had)} PTS`);
  const why = (y) => (y ? `<p>${rich(y.t)}</p>${y.more.map((m) => `<p class="muted">${rich(m)}</p>`).join("")}` : "");
  function fullResult(r, night) {
    const g = G(r.gid), me = X().mine.filter((ab) => ab === g.home || ab === g.away), ab = me[0], o = r.win === ab ? r.lose : r.win;
    const news = night.avail.filter((a) => a.gid === r.gid && me.includes(a.team)).map((a) => `<p>${av(a)}</p>`).join("");
    return `<article class="ru-card big" data-teams="${esc(`${g.away},${g.home}`)}">${hero(r.gid, "FINAL") || score(r.gid, r.win, r.lose)}
      ${beat("Deciding factor", why(r.why))}${beat("Lineup", news)}${beat("Profile", ids(T(ab).id))}${beat("Next", nextLine(ab))}
      <h4 class="ru-lbl">Difference Makers <small>PTS ${MT.tag("avg")}</small></h4>${[...(r.top[ab] || []).slice(0, 3), ...(r.top[o] || []).slice(0, 1)].map((p) => maker(p, 1)).join("")}</article>`;
  }
  function rowResult(r) {
    const t = r.top[r.win][0], g = G(r.gid);
    return `<article class="ru-card" data-teams="${esc(`${g.away},${g.home}`)}">${score(r.gid, r.win, r.lose)}${r.flags.length || r.dog >= 1 ? `<p class="ru-fl">${r.flags.map((f) => `<i class="ru-f ${f === "Upset" ? "up" : ""}">${f}</i>`).join("")}${r.dog >= 1 ? `<span>${esc(r.win)} was +${n1(r.dog)}</span>` : ""}</p>` : ""}
      ${r.why ? `<p>${rich(r.why.t)}</p>` : ""}${t ? maker(t, 1) : ""}</article>`;
  }
  function star(s) {
    return `<div class="ru-star">${face(s.id, s.name)}<div><b>${pl(s)}</b><small>${[link(s.team, nm(s.team)), who(s), s.from ? `from ${esc(s.from)}` : ""].filter(Boolean).join(" · ")}</small>
      <p>${stat(s)}</p><small>${s.won ? "W v" : "L v"} ${link(s.opp, nm(s.opp))}</small></div>${dv(s)}</div>`;
  }
  function brief(n) {
    let w = 0, l = 0;
    for (const r of n.games) { const g = G(r.gid), k = (ab) => (g.home === ab ? g.hr : g.ar); if (k(r.win)) w++; if (k(r.lose)) l++; }
    const ups = n.games.filter((r) => r.flags.includes("Upset"));
    return `<p class="ru-brief">${w + l ? `Ranked teams ${w}–${l}.` : ""} ${ups.length ? `Upset${ups.length > 1 ? "s" : ""}: ${join(ups.map((r) => `${esc(r.win)} over ${esc(r.lose)}`))}.` : "No upsets."}</p>`;
  }
  const bar = (nxt, right) => `<div class="ru-bar"><div class="mu-tog"><a class="${nxt ? "" : "on"}" href="${R("rundown")}">Results</a><a class="${nxt ? "on" : ""}" href="${R("rundown/next")}">Coming up</a></div>${right}</div>`;
  function results() {
    const ns = X().nights, n = ns[Math.min(S.day, ns.length - 1)];
    if (!n) return bar(0, "") + `<p class="pad muted">No finished games yet.</p>`;
    const news = n.avail.filter((a) => !X().mine.includes(a.team)), by = {};
    news.forEach((a) => (by[a.team] = by[a.team] || []).push(av(a)));
    const mv = (l, xs) => (xs.length ? `<div><small>${l}</small>${xs.map((m) => `<p>${link(m.t, nm(m.t))} <b>${m.by > 0 ? "▲" : "▼"}${Math.abs(m.by)}</b> <span class="rk">now #${m.rank}</span></p>`).join("")}</div>` : "");
    const mid = (n.ex.length ? `<h3 class="st-h">Where they went</h3><div class="ru-card">${n.ex.map((p) => `<p>${pl(p)}, ex-${esc(p.ex)}, now ${link(p.team, nm(p.team))}</p><p class="muted">${stat(p)}${p.avg != null ? ` (${ppg(p.avg)})` : ""}</p>`).join("")}</div>` : "") +
      (n.stars.length ? `<h3 class="st-h">Players to know<small>PTS ${MT.tag("avg")}</small></h3><div class="ru-card">${n.stars.slice(0, 5).map(star).join("")}</div>` : "") +
      (news.length ? `<h3 class="st-h">In and out</h3><div class="ru-card">${Object.entries(by).map(([ab, xs]) => `<p><b>${link(ab, ab)}</b> ${xs.join("; ")}</p>`).join("")}</div>` : "");
    return bar(0, `<div class="ru-nav"><button data-rd="1" ${S.day >= ns.length - 1 ? "disabled" : ""} aria-label="Earlier day">‹</button><b>${fmtDate(n.date)}</b><button data-rd="-1" ${S.day ? "" : "disabled"} aria-label="Later day">›</button></div>`) + brief(n) +
      sections(n.games, (r) => fullResult(r, n), rowResult, mid) +
      (S.day === 0 && (X().up.length || X().down.length) ? `<h3 class="st-h">On the move<small>${MT.tag("barthag")}, past week</small></h3><div class="ru-card ru-mv">${mv("Rising", X().up)}${mv("Falling", X().down)}</div>` : "");
  }

  // ---------- coming up ----------
  const outs = (r) => Object.entries(r.out).flatMap(([ab, xs]) => xs.slice(0, 3).map((a) => `<p>${pl(a)} (${esc(ab)} ${esc(a.pos)}, ${ppg(a.pts)}) missed ${a.missed === 1 ? "last game" : `last ${a.missed}`}</p>`)).join("");
  const lineOf = (gid) => { const m = inPX(gid) ? window.DIME_SLATE.market(gid) : {}, t = []; if (m.sp != null) t.push(window.DIME_SLATE.fav(gameOf(gid), m.sp)); if (m.tot != null) t.push(`O/U ${n1(m.tot)}`); return t.join(", "); };
  const watch = (ab, xs, n) => (xs || []).slice(0, n).map((p) => `<div class="ru-w">${face(p.id, p.name)}<span>${pl(p)}<small>${[esc(ab), who(p)].filter(Boolean).join(" · ")}</small></span><b>${w0(p.pts)}</b></div>`).join("");
  const clash = (cs) => cs.map((c) => `<div class="ru-cl"><small>${esc(c.t)}</small><div><span><b>${esc(c.a.ab)}</b> ${met(c.a)}</span><span><b>${esc(c.b.ab)}</b> ${met(c.b)}</span></div></div>`).join("");
  const faces = (r, g, n) => `<div class="ru-ws" style="--n:${n}">${watch(g.away, r.watch[g.away], n)}${watch(g.home, r.watch[g.home], n)}</div>`;
  const go = (abs) => (abs.some(has) ? `<p class="ru-go">${abs.filter(has).map((ab) => link(ab, `${nm(ab)} profile`)).join(" ")}</p>` : "");
  function fullPreview(r) {
    const g = G(r.gid);
    return `<article class="ru-card big" data-teams="${esc(`${g.away},${g.home}`)}">${hero(r.gid, [clock(g), esc(g.tv || "")].filter(Boolean).join(" · "))}${clash(r.clash)}
      <div class="ru-two ru-ids">${[g.away, g.home].map((ab) => `<div><b>${link(ab, nm(ab))}</b>${ids(r.id[ab] || [])}</div>`).join("")}</div>${beat("Missing", outs(r))}
      <h4 class="ru-lbl">Players to watch · PPG</h4>${faces(r, g, 3)}${go([g.away, g.home])}</article>`;
  }
  function rowPreview(r) {
    const g = G(r.gid), ln = lineOf(r.gid), o = outs(r);
    return `<article class="ru-card" data-teams="${esc(`${g.away},${g.home}`)}">${[[g.away, g.ar], [g.home, g.hr]].map(([ab, k], i) => `<div class="ru-t"><i class="sl-d" style="--glow:${teamGlow(ab) || "#777"}"></i>${rk(k)}<b>${link(ab, nm(ab))}</b><span>${i ? ln : [clock(g), esc(g.tv || "")].filter(Boolean).join(" · ")}</span></div>`).join("")}
      ${clash(r.clash.slice(0, 1))}<h4 class="ru-lbl">Players to watch · PPG</h4>${faces(r, g, 1)}${o ? beat("Missing", o) : ""}</article>`;
  }
  function meet(ab) {
    const t = T(ab), top = [...t.starters, ...t.bench].filter((p) => p.g >= 3).sort((a, b) => b.pts - a.pts).slice(0, 3);
    return `<div class="ru-meet" data-teams="${esc(ab)}" style="--t:${color(ab)}"><a href="${href(ab)}"><b>${esc(t.name)}</b><small>${[t.ap ? `#${t.ap}` : "", t.rec, t.conf].filter(Boolean).map(esc).join(" · ")}</small></a>${ids(t.id)}<div class="pp">${top.map((p) => `<p><span>${pl(p)} <small>${who(p)}</small></span><b>${ppg(p.pts)}</b></p>`).join("")}</div></div>`;
  }
  function ahead() {
    const as = X().ahead;
    let h = bar(1, "") + (X().meet.length ? `<h3 class="st-h">Meet two teams</h3><div class="ru-two">${X().meet.filter(has).map(meet).join("")}</div>` : "");
    if (!as.length) return h + `<p class="pad muted">No games on the schedule yet for today or later.</p>`;
    as.forEach((a, i) => { h += `<h2 class="ru-day">${fmtDate(a.date)}<small>${a.games.length} game${a.games.length > 1 ? "s" : ""}</small></h2>` + (i && !a.games.some((r) => inGroup(r.gid, "mine")) ? a.games.map(rowPreview).join("") : sections(a.games, fullPreview, rowPreview)); });
    return h;
  }
  const rundown = (arg) => (X() ? `<div class="scout">${arg === "next" ? ahead() : results()}</div>` : none);

  // ---------- team page ----------
  const AREA = { efg: ["Higher eFG%", "efg"], d_tov: ["Fewer turnovers (TO)", "tov"], orb: ["More offensive boards (OREB)", "orb"], ftr: ["More free throws made (FTM)", "ftr"] };
  function players(ps) {
    const cols = [["pts", "PPG"], ["reb", "REB"], ["ast", "AST"], ["min", "MIN"], ["ts", "TS%"]].filter(([k]) => ps.some((p) => p[k] != null));
    return `<table class="tm-ps"><thead><tr><th></th>${cols.map(([k, l]) => `<th>${k === "ts" ? MT.tag("ts") : l}</th>`).join("")}</tr></thead><tbody>${ps.map((p) => `<tr><td><div>${face(p.id, p.name)}<span>${pl(p)}<small>${[who(p), p.from ? `from ${esc(p.from)}` : "", p.g < 5 ? `${p.g} GP` : ""].filter(Boolean).join(" · ")}</small></span></div></td>${cols.map(([k]) => `<td>${w0(p[k])}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  }
  function team(arg) {
    if (!X()) return none;
    const ab = decodeURIComponent(arg || ""), t = X().teams[ab];
    if (!t) return `<p class="pad">No profile for that team. Dime keeps one for every Power 4 and ranked team. <a href="${R("teams")}">All teams</a></p>`;
    const tv = t.tv || {}, core = (k) => t.core.find((x) => x.m === k);
    const tile = (l, k, r, v) => `<button type="button" data-m="${k}"><small>${l}</small><b>${r ? `${ord(r)}<i> of ${X().nat}</i>` : "—"}</b><em>${v}</em></button>`;
    const ct = (l, k) => { const x = core(k); return tile(l, k, x && x.r, x ? `${MT.fmt(k, x.v)} ${MT.M[k][0]}` : ""); };
    let h = `<div class="scout" data-teams="${esc(ab)}"><a href="${R("teams")}" class="mback">‹ All teams</a>
      <div class="st-hero tm-hero" style="--ac:${color(ab)};--hc:#23262c"><span class="st-tag">${esc((t.conf || "").toUpperCase())}</span><div class="st-big a">${esc(ab)}<small>${[t.ap ? `#${t.ap}` : "", t.rec || "", t.crec ? `${t.crec} ${esc(t.conf)}` : ""].filter(Boolean).join(" · ")}</small></div><div class="tm-nm">${esc(t.name)}</div></div>
      <div class="mu-tiles">${ct("Offense", "adjoe")}${ct("Defense", "adjde")}${tile("Overall", "barthag", tv.rank && Math.round(tv.rank), `T-Rank${t.week ? ` ${t.week > 0 ? "▲" : "▼"}${Math.abs(t.week)}` : ""}`)}</div>${t.part ? `<p class="sl-note">${t.part} games tracked, all v Power 4.</p>` : ""}`;
    if (t.next) h += `<div class="ru-next"><small>Next</small><b>${nextLine(ab)}</b></div>`;
    h += `<h3 class="st-h">Starters</h3><div class="ru-card">${t.starters.length ? players(t.starters) : "No box score yet."}</div>`;
    if (t.bench.length) h += `<h3 class="st-h">Bench</h3><div class="ru-card">${players(t.bench)}</div>`;
    if (t.out.length) h += `<h3 class="st-h">Not playing</h3><div class="ru-card">${t.out.map((a) => `<p><b>${pl(a)}</b> ${who(a)}, ${ppg(a.pts)}</p><p class="muted">Missed ${a.missed === 1 ? "last game" : `last ${a.missed}`}. ${esc(ab)} ${a.rec[0]}–${a.rec[1]}.${a.up ? ` ${pl(a.up)} up from ${w0(a.up.was)} to ${ppg(a.up.now)}.` : ""}</p>`).join("")}</div>`;
    const li = (xs, e) => ids(xs) + (xs.length ? "" : `<p class="muted">${e}</p>`);
    h += `<div class="ru-two tm-sw"><div><h4>Strengths</h4>${li(t.good.map((x) => ({ ...x, g: 1 })), "None in the top 12")}</div><div class="w"><h4>Weak spots</h4>${li(t.bad.map((x) => ({ ...x, g: -1 })), "None in the bottom 12")}</div></div>`;
    if (t.style.length) h += `<h3 class="st-h">How they play<small>tap for all teams</small></h3><div class="ru-card">${t.style.map((x) => `<button type="button" data-m="${x.m}" class="tm-s ${MT.M[x.m][4] == null ? "nu" : x.r <= 12 ? "hi" : x.r > x.of - 12 ? "lo" : ""}"><span>${MT.M[x.m][0]}</span><strong>${MT.fmt(x.m, x.v)}</strong><em><i style="width:${Math.max(3, 100 * (1 - (x.r - 1) / x.of))}%"></i></em><b>${ord(x.r)}<small> of ${x.of}</small></b></button>`).join("")}</div>`;
    const rec = (x) => (x[0] + x[1] ? `${x[0]}–${x[1]}` : "—");
    h += `<h3 class="st-h">What wins out<small>W–L</small></h3><div class="ru-card tm-e"><div class="hd"><span>Than the opponent</span><b>Yes</b><b>No</b></div>${Object.entries(AREA).map(([k, [l, m]]) => `<div><span>${k === "efg" ? `Higher ${MT.tag(m)}` : l}</span><b>${rec(t.edge[k].won)}</b><b>${rec(t.edge[k].lost)}</b></div>`).join("")}</div>`;
    if (t.recent.length) h += `<h3 class="st-h">Last five</h3><div class="ru-card">${t.recent.map((gid) => { const g = G(gid), hm = g.home === ab, o = hm ? g.away : g.home, us = hm ? g.hs : g.as, th = hm ? g.as : g.hs; return `<div class="tm-g"><p><b class="${us > th ? "w" : "l"}">${us > th ? "W" : "L"} ${us}–${th}</b> ${g.neu || hm ? "v" : "at"} ${link(o, nm(o))} <small>${fmtDate(g.date)}</small></p>${why(X().why[gid])}</div>`; }).join("")}</div>`;
    if (t.left) h += `<h3 class="st-h">Who left<small>PPG last season</small></h3><div class="ru-card tm-e">${t.left.map((x) => `<div><span>${x.id ? pl(x) : esc(x.name)}<small>${x.to === "out of eligibility" ? "Out of eligibility" : esc(x.to || "")}${x.now != null ? `, ${ppg(x.now)} now` : ""}</small></span><b></b><b>${x.ppg ? w0(x.ppg) : "—"}</b></div>`).join("")}</div>`;
    return h + `</div>`;
  }

  // ---------- Teams tab: Top 25 in poll order, conferences in standings order ----------
  const wl = (r) => String(r || "0-0").split("-").map(Number), pct = (r) => { const [w, l] = wl(r); return w + l ? w / (w + l) : 0.5; };
  function standings(conf) {
    const ts = Object.values(X().teams).filter((t) => t.conf === conf).sort((a, b) => pct(b.crec) - pct(a.crec) || (a.ap || 99) - (b.ap || 99) || wl(b.crec)[0] - wl(a.crec)[0] || pct(b.rec) - pct(a.rec) || a.name.localeCompare(b.name));
    return `<details><summary>${conf} <small>${ts.length}</small></summary><table class="tm-st"><thead><tr><th></th><th>Conf</th><th>All</th></tr></thead><tbody>${ts.map((t) => `<tr><td><a href="${href(t.abbr)}"><i class="sl-d" style="--glow:${teamGlow(t.abbr) || "#777"}"></i>${rk(t.ap)}<span>${esc(t.name)}</span></a></td><td>${esc(t.crec || "0-0")}</td><td>${esc(t.rec || "—")}</td></tr>`).join("")}</tbody></table></details>`;
  }
  function picker() {
    if (!X()) return "";
    const top = X().poll.length ? X().poll.map((p) => ({ ab: p.abbr, ap: p.rank, name: p.name, rec: T(p.abbr).rec || p.rec })) : Object.values(X().teams).filter((t) => t.ap).map((t) => ({ ab: t.abbr, ap: t.ap, name: t.name, rec: t.rec })).sort((a, b) => a.ap - b.ap || a.name.localeCompare(b.name));
    const cell = (t) => { const x = `<i class="sl-d" style="--glow:${teamGlow(t.ab) || "#777"}"></i><small>${t.ap}</small><span>${esc(t.name)}</span><em>${esc(t.rec || "")}</em>`; return has(t.ab) ? `<a href="${href(t.ab)}">${x}</a>` : `<div>${x}</div>`; };
    return `<div class="scout tm-pick"><h3 class="st-h">Team profiles</h3><div class="ru-two">${X().mine.filter(has).map(meet).join("")}</div><details open><summary>Top 25</summary><div class="tm-gr" style="--n:${Math.ceil(top.length / 2)}">${top.map(cell).join("")}</div></details>${["Big 12", "Big Ten", "ACC", "SEC"].map(standings).join("")}</div>`;
  }
  function bind() {
    MT.bind();
    document.querySelectorAll("[data-rd]").forEach((b) => b.addEventListener("click", () => { S.day = Math.max(0, S.day + Number(b.dataset.rd)); render(); }));
  }
  window.DIME_SCOUT = { rundown, team, picker, link, links: go, bind };
})();
