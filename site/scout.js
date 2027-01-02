"use strict";
// College Rundown (#/cbb/rundown, #/cbb/rundown/next) and team pages (#/cbb/team/<abbr>). Look: scout.css.
// Reads cbb_scout.json, written by cbb_tracker/scouting.py: every sentence arrives ready-made, this file only lays it out.
(function () {
  const S = { day: 0, f: "all" }, MIN = "\u2212";
  const X = () => D.cbb_scout;
  const has = (ab) => !!(X() && X().teams[ab]);
  const href = (ab) => R(`team/${encodeURIComponent(ab)}`);
  const nm = (ab) => X().names[ab] || (X().teams[ab] || {}).name || ab;
  const link = (ab, txt) => (has(ab) ? `<a href="${href(ab)}">${esc(txt || ab)}</a>` : esc(txt || ab));
  const pl = (p, cls = "") => `<a class="${cls}" href="${R(`player/${encodeURIComponent(p.id)}`)}">${esc(p.name)}</a>`;
  const f1 = (v) => (v == null ? "—" : Number(v).toFixed(1)), sg = (v) => (v > 0 ? "+" : v < 0 ? MIN : "") + f1(Math.abs(v));
  const G = (gid) => X().games[gid] || {};
  const rk = (r) => (r ? `<small>${r}</small>` : "");
  const ord = (n) => n + (n % 100 >= 11 && n % 100 <= 13 ? "th" : ["th", "st", "nd", "rd"][n % 10] || "th");
  const color = (ab) => window.DIME_SLATE.color(ab);
  const none = `<p class="pad muted">The Rundown isn't available yet. It is built on each scheduled run.</p>`;
  const join = (xs) => (xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`);
  const inPX = (gid) => !!(PX() && PX().games[gid] && PX().games[gid].home);

  // ---------- groups ----------
  const GROUPS = [["mine", "Iowa State and Iowa"], ["top", "Top 25"], ["b1g", "Big Ten"], ["b12", "Big 12"], ["rest", "Rest of the Power 4"]];
  const CHIPS = [["all", "All"], ["mine", "Iowa teams"], ["top", "Top 25"], ["b1g", "Big Ten"], ["b12", "Big 12"]];
  function inGroup(gid, k) {
    const g = G(gid), c = [g.hc, g.ac];
    return k === "mine" ? X().mine.includes(g.home) || X().mine.includes(g.away) : k === "top" ? !!(g.hr || g.ar) : k === "b1g" ? c.includes("Big Ten") : k === "b12" ? c.includes("Big 12") : true;
  }
  const chips = () => `<div class="sl-chips">${CHIPS.map(([k, l]) => `<button data-rf="${k}" class="${S.f === k ? "on" : ""}">${l}</button>`).join("")}</div>`;
  // All: each game once, in the first group it fits. A chip: the whole group, with the Iowa teams' games kept in full.
  function sections(games, full, row) {
    const used = new Set();
    let h = "";
    for (const [k, l] of GROUPS) {
      if (S.f !== "all" && k !== S.f) continue;
      const gs = games.filter((r) => !used.has(r.gid) && inGroup(r.gid, k));
      gs.forEach((r) => used.add(r.gid));
      if (k === "mine") { h += `<h3 class="st-h">${l}</h3>` + (gs.map(full).join("") || idle()); continue; }
      if (gs.length && k === "rest") h += `<details class="ru-more"><summary>${l} <small>${gs.length} more game${gs.length > 1 ? "s" : ""}</small></summary>${gs.map(row).join("")}</details>`;
      else if (gs.length) h += `<h3 class="st-h">${l}<small>${gs.length} ${S.f === "all" && k !== "top" ? "more " : ""}game${gs.length > 1 ? "s" : ""}</small></h3>${gs.map(row).join("")}`;
      else if (S.f === k) h += `<p class="sl-note">No games in this group.</p>`;
    }
    return h;
  }
  const idle = () => `<div class="ru-card">${X().mine.filter(has).map((ab) => { const n = X().teams[ab].next, g = n && G(n); return `<p>${link(ab, nm(ab))} didn't play.${g ? ` Next: ${fmtDate(g.date)}, ${g.home === ab ? "v" : "at"} ${link(g.home === ab ? g.away : g.home, nm(g.home === ab ? g.away : g.home))}.` : ""}</p>`; }).join("")}</div>`;

  // ---------- results ----------
  const FLAG = { Upset: "up", Close: "", Overtime: "" };
  const flags = (r) => r.flags.map((f) => `<i class="ru-f ${FLAG[f] || ""}">${f}</i>`).join("");
  const statline = (p) => [`${n1(p.pts)} points`, p.reb != null ? `${n1(p.reb)} reb` : "", p.ast ? `${n1(p.ast)} ast` : "", p.fga != null ? `${n1(p.fga)} shots` : ""].filter(Boolean).join(", ");
  function score(gid, win, lose) {
    const g = G(gid), pts = (ab) => (g.home === ab ? g.hs : g.as), r = (ab) => (g.home === ab ? g.hr : g.ar);
    return [win, lose].map((ab, i) => `<div class="ru-t ${i ? "l" : ""}"><i class="sl-d" style="--glow:${teamGlow(ab) || "#777"}"></i>${rk(r(ab))}<b>${link(ab, nm(ab))}</b><em>${pts(ab) ?? ""}</em></div>`).join("");
  }
  const bars = (xs) => { const ps = [...xs].sort((a, b) => (b.add || 0) - (a.add || 0)); const mx = Math.max(1, ...ps.map((p) => Math.abs(p.add || 0))); return ps.map((p) => `<div class="ru-b"><span>${pl(p)}<small>${statline(p)}</small></span><em><i class="${p.add < 0 ? "n" : ""}" style="width:${Math.round(100 * Math.abs(p.add || 0) / mx)}%"></i></em><b>${p.add == null ? "—" : sg(p.add)}</b></div>`).join(""); };
  const hero = (gid, tag) => (inPX(gid) ? `<a class="st-link" href="${R(`game/${encodeURIComponent(gid)}`)}">${window.DIME_SLATE.hero(gid, tag)}</a>` : `<div class="ru-card">${tag}</div>`);
  const av = (a) => (a.t === "out" ? `${pl(a)} (${f1(a.pts)} a game) didn't play. Played in the game before.`
    : a.t === "back" ? `${pl(a)} returned after missing ${a.n} games and scored ${n1(a.had)}.` : `${pl(a)} played for the first time this season and scored ${n1(a.had)}.`);
  const nextLine = (ab) => { const n = has(ab) && X().teams[ab].next, g = n && G(n); if (!g) return ""; const o = g.home === ab ? g.away : g.home; return `${fmtDate(g.date)}, ${g.home === ab ? "v" : "at"} ${link(o, nm(o))}${has(o) && X().teams[o].rec ? ` (${X().teams[o].rec})` : ""}`; };
  const beat = (k, t) => (t ? `<p class="ru-beat"><b>${k}</b><span>${t}</span></p>` : "");
  function fullResult(r, night) {
    const g = G(r.gid), me = X().mine.filter((ab) => ab === g.home || ab === g.away), ab = me[0], won = r.win === ab;
    const news = night.avail.filter((a) => a.gid === r.gid && me.includes(a.team)).map(av);
    return `<article class="ru-card big">${hero(r.gid, "FINAL")}
      ${beat("Why", r.why ? esc(r.why.t) : "")}${beat("Lineup", news.join(" "))}${beat("Who they are", esc(X().teams[ab].id))}${beat("Next", nextLine(ab))}
      <div class="ru-lbl">Who made the difference <small>points above an average shooter on the same shots</small></div>${bars(won ? [...r.top[r.win], ...r.top[r.lose].slice(0, 1)] : [...r.top[r.lose], ...r.top[r.win].slice(0, 1)])}</article>`;
  }
  function rowResult(r) {
    const t = r.top[r.win][0];
    return `<article class="ru-card">${score(r.gid, r.win, r.lose)}${r.flags.length || r.dog >= 1 ? `<p class="ru-fl">${flags(r)}${r.dog >= 1 ? `<span>${esc(nm(r.win))} was a ${n1(r.dog)}-point underdog</span>` : ""}</p>` : ""}
      ${r.why ? `<p>${esc(r.why.t)}</p>` : ""}${t ? `<p class="muted">${pl(t)}: ${statline(t)}.</p>` : ""}</article>`;
  }
  function star(s) {
    return `<div class="ru-star">${face(s.id, s.name)}<div><b>${pl(s)}</b><small>${[link(s.team, nm(s.team)), s.pos, s.from ? `from ${esc(s.from)}` : ""].filter(Boolean).join(" · ")}</small>
      <p>${statline(s)} in a ${s.won ? "win over" : "loss to"} ${link(s.opp, nm(s.opp))}. Averages ${f1(s.avg)}.</p></div></div>`;
  }
  function brief(n) {
    const rks = n.games.filter((r) => { const g = G(r.gid); return g.hr || g.ar; });
    let w = 0, l = 0;
    for (const r of rks) { const g = G(r.gid), R_ = (ab) => (g.home === ab ? g.hr : g.ar); if (R_(r.win)) w++; if (R_(r.lose)) l++; }
    const ups = n.games.filter((r) => r.flags.includes("Upset"));
    return `<p class="ru-brief">${w + l ? `Ranked teams went ${w}–${l}.` : "No ranked teams played."} ${ups.length ? `${ups.length === 1 ? "The upset" : "Upsets"}: ${join(ups.map((r) => `${esc(nm(r.win))} over ${esc(nm(r.lose))}`))}.` : "No upsets."}</p>`;
  }
  function results() {
    const ns = X().nights, n = ns[Math.min(S.day, ns.length - 1)];
    if (!n) return `<p class="pad muted">No finished games yet.</p>`;
    const all = S.f === "all", show = (ab, gid) => all || inGroup(gid, S.f);
    const news = n.avail.filter((a) => show(a.team, a.gid) && !(X().mine.includes(a.team) && (all || S.f === "mine")));
    const stars = n.stars.filter((s) => show(s.team, s.gid)).slice(0, 5);
    const mv = (l, xs) => (xs.length ? `<div><small>${l}</small>${xs.map((m) => `<p>${link(m.t, nm(m.t))} <b>${m.by > 0 ? "▲" : "▼"}${Math.abs(m.by)}</b> <span class="muted">to ${ord(m.rank)}</span></p>`).join("")}</div>` : "");
    let h = `<div class="ru-nav"><button data-rd="1" ${S.day >= ns.length - 1 ? "disabled" : ""} aria-label="Earlier day">‹</button><b>${fmtDate(n.date)}</b><button data-rd="-1" ${S.day ? "" : "disabled"} aria-label="Later day">›</button></div>${all ? brief(n) : ""}`;
    const secs = sections(n.games, (r) => fullResult(r, n), rowResult);
    const cut = all ? secs.indexOf(`<h3 class="st-h">Top 25`) : 0, at = cut < 0 ? secs.length : cut;
    h += secs.slice(0, at);
    if (n.ex.length && (all || S.f === "mine")) h += `<h3 class="st-h">Where they went</h3><div class="ru-card">${n.ex.map((p) => `<p>${pl(p)}, who left ${esc(nm(p.ex))}, had ${statline(p)} for ${link(p.team, nm(p.team))}. Averages ${f1(p.avg)}.</p>`).join("")}</div>`;
    if (stars.length) h += `<h3 class="st-h">Players to know<small>best scoring nights</small></h3><div class="ru-card">${stars.map(star).join("")}</div>`;
    if (news.length) h += `<h3 class="st-h">In and out<small>regulars only</small></h3><div class="ru-card">${news.map((a) => `<p>${link(a.team, nm(a.team))}: ${av(a)}</p>`).join("")}</div>`;
    h += secs.slice(at);
    if (all && S.day === 0 && (X().up.length || X().down.length)) h += `<h3 class="st-h">On the move<small>Barttorvik rank, past week</small></h3><div class="ru-card ru-mv">${mv("Rising", X().up)}${mv("Falling", X().down)}</div>`;
    return h;
  }

  // ---------- coming up ----------
  const outs = (r) => Object.entries(r.out).flatMap(([ab, xs]) => xs.slice(0, 3).map((a) => `${pl(a)} (${esc(ab)}, ${f1(a.pts)} a game) has missed ${a.missed === 1 ? "the last game" : `${a.missed} straight`}`));
  const lineOf = (gid) => { const m = inPX(gid) ? window.DIME_SLATE.market(gid) : {}, t = []; if (m.sp != null) t.push(window.DIME_SLATE.fav(gameOf(gid), m.sp)); if (m.tot != null) t.push(`total ${n1(m.tot)}`); return t.join(", "); };
  const clock = (g) => new Date(g.start).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  const watch = (ab, xs, n) => (xs || []).slice(0, n).map((p) => `<div class="ru-w">${face(p.id, p.name)}<span>${pl(p)}<small>${esc(ab)}${p.from ? ` · from ${esc(p.from)}` : ""}</small></span><b>${f1(p.pts)}</b></div>`).join("");
  function fullPreview(r) {
    const g = G(r.gid);
    return `<article class="ru-card big">${hero(r.gid, [clock(g), esc(g.tv || "")].filter(Boolean).join(" · "))}
      ${beat("The matchup", r.clash.map(esc).join(" "))}${[g.away, g.home].map((ab) => beat(esc(nm(ab)), esc(r.id[ab] || ""))).join("")}${beat("Missing", outs(r).length ? outs(r).join("; ") + "." : "")}
      <div class="ru-lbl">Players to watch <small>points a game</small></div><div class="ru-ws">${watch(g.away, r.watch[g.away], 3)}${watch(g.home, r.watch[g.home], 3)}</div>
      <p class="ru-go">${link(g.away, `${nm(g.away)} profile`)} ${link(g.home, `${nm(g.home)} profile`)}</p></article>`;
  }
  function rowPreview(r) {
    const g = G(r.gid), t = [g.away, g.home].map((ab) => (r.watch[ab] || [])[0]).filter(Boolean), ln = lineOf(r.gid);
    return `<article class="ru-card">${[[g.away, g.ar], [g.home, g.hr]].map(([ab, k], i) => `<div class="ru-t"><i class="sl-d" style="--glow:${teamGlow(ab) || "#777"}"></i>${rk(k)}<b>${link(ab, nm(ab))}</b><span>${i ? ln : [clock(g), esc(g.tv || "")].filter(Boolean).join(" · ")}</span></div>`).join("")}
      ${r.clash.length ? `<p>${esc(r.clash[0])}</p>` : ""}<p class="muted">Watch ${join(t.map((p) => `${pl(p)} (${f1(p.pts)})`))}.${outs(r).length ? ` Missing: ${outs(r).slice(0, 2).join("; ")}.` : ""}</p></article>`;
  }
  function meet(ab) {
    const t = X().teams[ab], top = [...t.starters, ...t.bench].filter((p) => p.g >= 3).sort((a, b) => b.pts - a.pts).slice(0, 3);
    return `<a class="ru-meet" href="${href(ab)}" style="--t:${color(ab)}"><b>${esc(t.name)}</b><small>${[t.conf, t.rec, t.ap ? `No. ${t.ap}` : ""].filter(Boolean).map(esc).join(" · ")}</small><p>${esc(t.id)}</p><small>${top.map((p) => `${esc(p.name)} ${f1(p.pts)}`).join(", ")}</small></a>`;
  }
  function ahead() {
    const as = X().ahead;
    let h = S.f === "all" && X().meet.length ? `<h3 class="st-h">Meet two teams<small>new pair every day</small></h3><div class="ru-two">${X().meet.filter(has).map(meet).join("")}</div>` : "";
    if (!as.length) return h + `<p class="pad muted">No games on the schedule yet for today or later.</p>`;
    as.forEach((a, i) => {
      if (S.f !== "all" && !a.games.some((r) => inGroup(r.gid, S.f))) { if (!i) h += `<p class="sl-note">No games in this group on ${fmtDate(a.date)}.</p>`; return; }
      h += `<h2 class="ru-day">${fmtDate(a.date)}<small>${a.games.length} game${a.games.length > 1 ? "s" : ""}</small></h2>`;
      h += i && S.f === "all" && !a.games.some((r) => inGroup(r.gid, "mine")) ? a.games.map(rowPreview).join("") : sections(a.games, fullPreview, rowPreview);
    });
    return h;
  }
  function rundown(arg) {
    if (!X()) return none;
    const nxt = arg === "next";
    return `<div class="scout"><h1 class="ru-h1">Rundown</h1><div class="mu-tog"><a class="${nxt ? "" : "on"}" href="${R("rundown")}">Results</a><a class="${nxt ? "on" : ""}" href="${R("rundown/next")}">Coming up</a></div>${chips()}${nxt ? ahead() : results()}
      <p class="sl-note">Ranks in brackets are among ${X().p4n} Power 4 teams. Written by code from box scores and ratings; see the <a href="${R("guide")}">Guide</a>.</p></div>`;
  }

  // ---------- team page ----------
  const AREA = { efg: "Shooting", d_tov: "Turnovers", orb: "Offensive rebounds", ftr: "Free throws" };
  const PCT = { efg: "eFG%", d_efg: "opp. eFG%", tov: "per 100 plays", d_tov: "per 100 plays", orb: "% of misses", drb: "% of misses", ftr: "per 100 shots", d_ftr: "per 100 shots", tpar: "% of shots" };
  function player(p) {
    const st = [["pts", "Pts"], ["reb", "Reb"], ["ast", "Ast"], ["min", "Min"], ["ts", "TS%"], ["tp", "3P%"]].filter(([k]) => p[k] != null);
    return `<div class="tm-p">${face(p.id, p.name)}<div><b>${pl(p)}</b><small>${[p.pos, p.from ? `from ${esc(p.from)}` : "", p.g ? `${p.g} game${p.g > 1 ? "s" : ""}` : ""].filter(Boolean).join(" · ")}</small></div><dl>${st.map(([k, l]) => `<div><dt>${l}</dt><dd>${f1(p[k])}</dd></div>`).join("")}</dl></div>`;
  }
  function team(arg) {
    if (!X()) return none;
    const ab = decodeURIComponent(arg || ""), t = X().teams[ab];
    if (!t) return `<p class="pad">No profile for that team. Dime keeps one for every Power 4 and ranked team. <a href="${R("teams")}">All teams</a></p>`;
    const n = X().p4n, tv = t.tv || {}, asof = ((D.cbb_teams || {}).torvik || {}).asof;
    const tile = (l, v, s) => `<div><small>${l}</small><b>${v ? ord(v) : "—"}</b><em>${s}</em></div>`;
    let h = `<div class="scout"><a href="${R("teams")}" class="mback">‹ All teams</a>
      <div class="st-hero tm-hero" style="--ac:${color(ab)};--hc:#23262c"><span class="st-tag">${esc((t.conf || "").toUpperCase())}</span><div class="st-big a">${esc(ab)}<small>${[t.ap ? `#${t.ap}` : "", t.rec || "", t.crec ? `${t.crec} ${esc(t.conf)}` : ""].filter(Boolean).join(" · ")}</small></div></div>
      <h1 class="ru-h1">${esc(t.name)}</h1><p class="tm-id">${esc(t.id)}</p>
      <div class="mu-tiles">${tile("Offense", tv.adjoe_rk, "nationally")}${tile("Defense", tv.adjde_rk, "nationally")}${tile("Overall", tv.rank && Math.round(tv.rank), t.week ? `${t.week > 0 ? "up" : "down"} ${Math.abs(t.week)} this week` : "nationally")}</div>
      <p class="sl-note">${asof ? `Barttorvik ratings from ${fmtDate(asof)}, adjusted for opponent.` : "No ratings saved yet."}${t.part ? ` Dime only has this team's ${t.part} games against Power 4 opponents, so the player averages below come from those.` : ""}</p>`;
    if (t.next) { const g = G(t.next), o = g.home === ab ? g.away : g.home; h += `<a class="ru-next" href="${R(inPX(t.next) ? `game/${encodeURIComponent(t.next)}` : "board")}"><small>Next</small><b>${g.neu ? "v" : g.home === ab ? "v" : "at"} ${esc(nm(o))}</b><span>${fmtDate(g.date)}, ${clock(g)}${g.tv ? `, ${esc(g.tv)}` : ""}</span></a>`; }
    h += `<h3 class="st-h">Starters<small>last game's lineup</small></h3><div class="ru-card">${t.starters.map(player).join("") || "No box score yet."}</div>`;
    if (t.bench.length) h += `<h3 class="st-h">Off the bench</h3><div class="ru-card">${t.bench.map(player).join("")}</div>`;
    if (t.out.length) h += `<h3 class="st-h">Not playing</h3><div class="ru-card">${t.out.map((a) => `<p>${pl(a)}, ${f1(a.pts)} points a game, has missed ${a.missed === 1 ? "the last game" : `the last ${a.missed} games`}. ${esc(ab)} is ${a.rec[0]}–${a.rec[1]} in that stretch.${a.up ? ` ${pl(a.up)} has gone from ${f1(a.up.was)} to ${f1(a.up.now)} points a game.` : ""}</p>`).join("")}</div>`;
    if (t.good.length || t.bad.length) h += `<h3 class="st-h">Strengths and weak spots</h3><div class="ru-two tm-sw"><div><small>Strengths</small>${t.good.map((x) => `<p>${esc(x[0].toUpperCase() + x.slice(1))}</p>`).join("") || "<p>None in the top 12</p>"}</div><div class="w"><small>Weak spots</small>${t.bad.map((x) => `<p>${esc(x[0].toUpperCase() + x.slice(1))}</p>`).join("") || "<p>None in the bottom 12</p>"}</div></div>`;
    if (t.style.length) {
      const tempo = tv.adjt_rk ? `<div class="tm-s"><span>Tempo<small>1st = fastest</small></span><em><i style="width:${Math.max(3, 100 * (1 - (tv.adjt_rk - 1) / X().nat))}%"></i></em><b>${ord(tv.adjt_rk)}</b></div>` : "";
      h += `<h3 class="st-h">How they play<small>rank of ${n} Power 4 teams</small></h3><div class="ru-card">${t.style.map((s) => `<div class="tm-s ${s.k === "tpar" ? "nu" : s.r <= 12 ? "hi" : s.r > n - 12 ? "lo" : ""}"><span>${esc(s.l)}<small>${f1(s.v)} ${PCT[s.k]}</small></span><em><i style="width:${Math.max(3, 100 * (1 - (s.r - 1) / n))}%"></i></em><b>${ord(s.r)}</b></div>`).join("")}${tempo}<p class="sl-note">Longer bar is better, except three-point volume and tempo, which are style. Tempo is ranked nationally.</p></div>`;
    }
    const rec = (x) => (x[0] + x[1] ? `${x[0]}–${x[1]}` : "—");
    h += `<h3 class="st-h">What wins out<small>record this season</small></h3><div class="ru-card tm-e"><div class="hd"><span></span><b>Won it</b><b>Lost it</b></div>${Object.entries(AREA).map(([k, l]) => `<div><span>${l}</span><b>${rec(t.edge[k].won)}</b><b>${rec(t.edge[k].lost)}</b></div>`).join("")}<p class="sl-note">${esc(ab)}'s record when it beat the other team in each area, and when it didn't.</p></div>`;
    if (t.recent.length) h += `<h3 class="st-h">Last five</h3><div class="ru-card">${t.recent.map((gid) => { const g = G(gid), hm = g.home === ab, o = hm ? g.away : g.home, us = hm ? g.hs : g.as, th = hm ? g.as : g.hs; return `<div class="tm-g"><p><b class="${us > th ? "w" : "l"}">${us > th ? "W" : "L"} ${us}–${th}</b> ${g.neu || hm ? "v" : "at"} ${link(o, nm(o))} <small>${fmtDate(g.date)}</small></p>${X().why[gid] ? `<p class="muted">${esc(X().why[gid])}</p>` : ""}</div>`; }).join("")}</div>`;
    if (t.left) h += `<h3 class="st-h">Who left<small>last season's points</small></h3><div class="ru-card">${t.left.map((x) => `<p>${x.id ? pl(x) : esc(x.name)}${x.ppg ? ` (${f1(x.ppg)})` : ""}, ${x.id ? "now at " : x.to === "NBA" ? "to the " : ""}${esc(x.to || "")}${x.now != null ? `, averaging ${f1(x.now)}` : ""}.</p>`).join("")}</div>`;
    return h + `</div>`;
  }

  // Teams tab: one tap to any profile.
  function picker() {
    if (!X()) return "";
    const ts = Object.values(X().teams), mine = X().mine.filter(has), by = (a, b) => a.name.localeCompare(b.name);
    const grp = (l, xs, open) => (xs.length ? `<details ${open ? "open" : ""}><summary>${l} <small>${xs.length}</small></summary><div class="tm-gr">${xs.sort(by).map((t) => `<a href="${href(t.abbr)}"><i class="sl-d" style="--glow:${teamGlow(t.abbr) || "#777"}"></i>${rk(t.ap)}<span>${esc(t.name)}</span></a>`).join("")}</div></details>` : "");
    return `<div class="scout tm-pick"><h3 class="st-h">Team profiles</h3><div class="ru-two">${mine.map(meet).join("")}</div>${grp("Top 25", ts.filter((t) => t.ap), true)}${grp("Big Ten", ts.filter((t) => t.conf === "Big Ten"))}${grp("Big 12", ts.filter((t) => t.conf === "Big 12"))}${grp("ACC", ts.filter((t) => t.conf === "ACC"))}${grp("SEC", ts.filter((t) => t.conf === "SEC"))}${grp("Ranked earlier this season", ts.filter((t) => t.was && t.part))}</div>`;
  }
  const links = (abs) => (abs.some(has) ? `<p class="ru-go">${abs.filter(has).map((ab) => link(ab, `${nm(ab)} profile`)).join(" ")}</p>` : "");
  function bind() {
    document.querySelectorAll("[data-rf]").forEach((b) => b.addEventListener("click", () => { S.f = b.dataset.rf; render(); }));
    document.querySelectorAll("[data-rd]").forEach((b) => b.addEventListener("click", () => { S.day = Math.max(0, S.day + Number(b.dataset.rd)); render(); }));
  }
  window.DIME_SCOUT = { rundown, team, picker, link, links, bind };
})();
