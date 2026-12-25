"use strict";
// Board, game by game (same idea as Stix's gameboard.js). Row 1: name, line move since open, last game's minutes, season
// average. Row 2: line and actual for the last 5 games plus this one, and the volume behind the stat: shot attempts with
// free throw attempts (points), rebound chances, potential assists, three-point attempts.
(function () {
  const MINUS = "\u2212", C1 = 216, C2 = 160, H = 50;
  const TABS = [
    { mk: "player_points", label: "Points", st: "pts", vol: "fga", vl: "FGA", sub: "fta", sl: "FTA", big: 2 },
    { mk: "player_rebounds", label: "Reb", st: "reb", vol: "rc", vl: "Reb chances", big: 1 },
    { mk: "player_assists", label: "Ast", st: "ast", vol: "pot", vl: "Potential ast", big: 1 },
    { mk: "player_threes", label: "3PM", st: "fg3m", vol: "fg3a", vl: "3PA", big: 1 },
  ];
  const GB = { mk: "player_points" };
  const tabs = () => TABS.filter((t) => PX().markets.some((m) => m.id === t.mk));
  const td = () => tabs().find((t) => t.mk === GB.mk) || tabs()[0];
  const f1 = (v) => v.toFixed(1), whole = (v) => String(Math.round(v));
  const signed = (v) => (v > 0 ? "+" : v < 0 ? MINUS : "") + n1(Math.abs(v));
  const last = (n) => { const p = String(n || "").trim().split(/\s+/); while (p.length > 1 && /^(jr\.?|sr\.?|ii|iii|iv|v)$/i.test(p[p.length - 1])) p.pop(); return p.length > 1 ? p.slice(1).join(" ") : p[0] || ""; };
  // Team primary colors, brightened where the real one is near black. General knowledge, not from a feed.
  const COLOR = { ATL: "#c8102e", BOS: "#007a33", BKN: "#55606e", CHA: "#00788c", CHI: "#ce1141", CLE: "#860038", DAL: "#0053bc", DEN: "#1d4f91", DET: "#c8102e", GS: "#1d428a", HOU: "#ce1141", IND: "#1c4a8f", LAC: "#c8102e", LAL: "#552583", MEM: "#5d76a9", MIA: "#98002e", MIL: "#00602b", MIN: "#236192", NO: "#8c1a3c", NY: "#006bb6", OKC: "#007ac1", ORL: "#0077c0", PHI: "#006bb6", PHX: "#e56020", POR: "#e03a3e", SAC: "#5a2d81", SA: "#5f6b73", TOR: "#ce1141", UTAH: "#4b2e83", WSH: "#1d4f91" };

  function info(r, t) {
    const g = gameOf(r.gid), p = PX().players[r.aid] || { name: r.aid };
    const past = played(r.aid, g.date), five = past.slice(-5).map((x) => ({ line: (((PX().last || {})[r.aid] || {})[t.mk] || {})[x.g] ?? null, act: x[t.st], vol: x[t.vol] ?? null, sub: t.sub ? x[t.sub] ?? null : null }));
    const mins = past.map((x) => x.min).filter((v) => v != null), before = mins.slice(0, -1), vals = past.map((x) => x[t.st]).filter((v) => v != null);
    const hist = (r.l.hist && r.l.hist.length ? r.l.hist : [["", r.l.line]]).map(([c, v]) => ({ t: Date.parse(c) || 0, v }));
    const prior = five.filter((w) => w.line != null), log = past[past.length - 1];
    return { ...r, p, five, hist, open: hist[0].v, now: r.l.line, act: r.l.act ?? null, starter: !log || !!log.st, min1: mins.length ? mins[mins.length - 1] : null, minAvg: mean(before), avg: mean(vals), lastLine: prior.length ? prior[prior.length - 1].line : null };
  }
  // Amber boxes. Starting thresholds, not tuned: line since open 1+ and 10%+; line vs his last game's line 15%+ (2+ points,
  // or 1+ for the other stats); last game's minutes 8+ away from his average before it.
  const hiOpen = (o) => Math.abs(o.now - o.open) >= 1 && Math.abs(o.now - o.open) / o.open >= 0.1;
  const hiLine = (o, t) => o.lastLine > 0 && Math.abs(o.now - o.lastLine) >= t.big && Math.abs(o.now - o.lastLine) / o.lastLine >= 0.15;
  const hiMin = (o) => o.min1 != null && o.minAvg != null && Math.abs(o.min1 - o.minAvg) >= 8;

  function spark(o, t0, t1) {
    const w = 40, h = 13, vs = o.hist.map((p) => p.v), lo = Math.min(...vs), hi = Math.max(...vs), span = Math.max(hi - lo, 1), mid = (hi + lo) / 2;
    const X = (t) => (t1 > t0 ? 2 + ((Math.max(t0, t) - t0) / (t1 - t0)) * (w - 4) : 2), Y = (v) => h / 2 - ((v - mid) / span) * (h - 5);
    let d = `M2 ${f1(Y(o.hist[0].v))}`; for (const p of o.hist.slice(1)) d += `H${f1(X(p.t))}V${f1(Y(p.v))}`; d += `H${w - 2}`;
    const c = o.now > o.open ? "var(--over)" : o.now < o.open ? "var(--under)" : "var(--muted)";
    return `<svg width="${w}" height="${h}" aria-hidden="true"><path d="${d}" fill="none" stroke="${c}" stroke-width="1.6"/><circle cx="${w - 2}" cy="${f1(Y(o.now))}" r="2" fill="${c}"/></svg>`;
  }
  function chart(o, t) {
    const step = C1 / 6, vals = o.five.map((w) => w.line).filter((v) => v != null).concat(o.now), lo = Math.min(...vals), hi = Math.max(...vals);
    const ly = (v) => H - (21 + (hi > lo ? (v - lo) / (hi - lo) : 0.5) * 7);
    let s = `<svg viewBox="0 0 ${C1} ${H}" role="img" aria-label="Line and actual, last 5 games">`;
    if (hiLine(o, t)) s += `<rect class="gmb-box" x="${5 * step + 1}" y="1" width="${step - 2}" height="${H - 3}" rx="6"/>`;
    const cols = o.five.concat([{ line: o.now, act: o.act, dnp: o.l.res === "void" }]), off = 6 - cols.length;
    cols.forEach((c, i) => {
      const cx = step * (i + off) + step / 2;
      if (c.act == null) { if (c.dnp) s += `<text x="${f1(cx)}" y="${H - 4}" text-anchor="middle" font-size="9.5" fill="var(--muted)">DNP</text>`; return; }
      let top = H - 15, col = "var(--muted)";
      if (c.line > 0 && c.act !== c.line) {
        const y = ly(c.line), over = c.act > c.line, h = H - (H - y) * (c.act / c.line);
        top = over ? Math.max(14, Math.min(y - 4, h)) : Math.min(H - 14, Math.max(y + 4, h)); col = over ? "var(--over)" : "var(--under)";
      }
      s += `<rect x="${f1(cx - 13)}" y="${f1(top)}" width="26" height="${f1(H - top)}" rx="3" fill="${col}" opacity=".2"/><text x="${f1(cx)}" y="${H - 3.5}" text-anchor="middle" font-size="10.5" font-weight="700" fill="${col}">${whole(c.act)}</text>`;
    });
    const seq = cols.map((c, i) => ({ x: step * (i + off) + step / 2, v: c.line, now: i === cols.length - 1 })).filter((c) => c.v != null);
    if (seq.length > 1) s += `<polyline fill="none" stroke="var(--ink)" opacity=".5" points="${seq.map((c) => `${f1(c.x)},${f1(ly(c.v))}`).join(" ")}"/>`;
    for (const c of seq) s += `<circle cx="${f1(c.x)}" cy="${f1(ly(c.v))}" r="${c.now ? 2.8 : 1.8}" fill="var(--${c.now ? "accent" : "ink"})"/><text x="${f1(c.x)}" y="${f1(ly(c.v) - 5)}" text-anchor="middle" font-size="${c.now ? 11.5 : 9.5}" font-weight="${c.now ? 750 : 500}" fill="var(--${c.now ? "accent" : "muted"})">${n1(c.v)}</text>`;
    return s + "</svg>";
  }
  function volume(o, t) {
    const step = C2 / 5, off = 5 - o.five.length, X = (i) => step * (i + off) + step / 2, pts = o.five.map((w, i) => ({ i, v: w.vol, s: w.sub })).filter((p) => p.v != null);
    let s = `<svg viewBox="0 0 ${C2} ${H}" role="img" aria-label="${t.vl}, last 5 games"><text class="gmb-lab" x="${C2 - 2}" y="6.5" text-anchor="end">${t.vl}${t.sub ? ` <tspan fill="var(--accent)">/ ${t.sl}</tspan>` : ""}</text>`;
    if (!pts.length) return s + "</svg>";
    const vs = pts.map((p) => p.v), lo = Math.min(...vs), hi = Math.max(...vs), span = Math.max(hi - lo, 6), bot = t.sub ? 17 : 6, mid = (hi + lo) / 2;
    const Y = (v) => 24 + (H - 24 - bot) * (0.5 - (v - mid) / span);
    if (pts.length > 1) s += `<polyline fill="none" stroke="var(--push)" stroke-width="1.2" opacity=".55" points="${pts.map((p) => `${f1(X(p.i))},${f1(Y(p.v))}`).join(" ")}"/>`;
    for (const p of pts) {
      s += `<circle cx="${f1(X(p.i))}" cy="${f1(Y(p.v))}" r="2.2" fill="var(--push)"/><text x="${f1(X(p.i))}" y="${f1(Y(p.v) - 4.5)}" text-anchor="middle" font-size="10" fill="var(--ink)">${whole(p.v)}</text>`;
      if (p.s != null) s += `<text x="${f1(X(p.i))}" y="${H - 3.5}" text-anchor="middle" font-size="9.5" font-weight="600" fill="var(--accent)">${whole(p.s)}</text>`;
    }
    return s + "</svg>";
  }
  function row(o, t, t0, t1) {
    const d = o.now - o.open;
    return `<a class="gmb-r" data-q="${esc(o.p.name.toLowerCase())}" href="${R(`player/${encodeURIComponent(o.aid)}/${t.mk}`)}"><div class="gmb-t">${face(o.aid, o.p.name)}<span class="gmb-n">${esc(last(o.p.name))}</span>${updIcon(o.aid)}<span class="gmb-pos">${esc(o.p.pos || "")}${o.starter ? "" : " · bench"}</span>` +
      (o.l.hist ? `<span class="gmb-mv${hiOpen(o) ? " gmb-hi" : ""}" title="Line since open">${spark(o, t0, t1)}<b class="${d > 0 ? "up" : d < 0 ? "dn" : "flat"}">${d ? signed(d) : "0"}</b></span>` : "") +
      `<span class="gmb-m${hiMin(o) ? " gmb-hi" : ""}" title="Minutes last game"><i>Min</i> ${o.min1 == null ? MINUS : whole(o.min1)}</span><span class="gmb-m ad" title="Season average"><i>Avg</i> ${o.avg == null ? MINUS : f1(o.avg)}</span></div>` +
      `<div class="gmb-g">${chart(o, t)}${volume(o, t)}</div></a>`;
  }
  // Opponent's defense rank by position, the same scale as the Defense tab: 30 = worst, 1 = toughest. NBA only.
  function teamHead(team, opp, t, date) {
    const ranks = (PX().def_board || {})[date] || {}, conf = MODE === "cbb" ? Object.values(PX().games).map((g) => (g.home === team ? g.hc : g.away === team ? g.ac : "")).find(Boolean) : "";
    const chips = MODE === "cbb" || !opp ? "" : POS_LIST.map((pos) => { const k = (ranks[`${t.mk}|${pos}`] || {})[opp]; return k ? `<span class="gmb-dp ${k >= 23 ? "easy" : k <= 8 ? "tough" : ""}"><i>${pos}</i> <b>${k}</b></span>` : ""; }).join("");
    return `<div class="gmb-th"><b>${esc(team)}</b><span class="gmb-def"${chips ? ` title="${esc(opp)} defense rank by position: 30 = worst, 1 = toughest"` : ""}>${chips ? `<i>vs ${esc(opp)} D</i>${chips}` : conf ? `<i>${esc(conf)}</i>` : ""}</span></div>`;
  }
  const spread = (g, gid) => { const sp = MODE === "cbb" ? ((PX().game_lines || {})[gid] || {}).sp : g.sp; return sp == null ? "" : sp === 0 ? "PK" : `${esc(sp < 0 ? g.home : g.away)} ${MINUS}${Math.abs(sp)}`; };

  function view() {
    if (!PX()) return `<p class="muted pad">No player prop data yet. It's built on each scheduled run; check the <a href="${R("log")}">Log</a>.</p>`;
    const t = td(), date = dayET(P.day), all = propRows(date).filter((r) => r.mk === t.mk);
    const cbb = MODE === "cbb", lined = new Set(all.map((r) => r.gid)), every = [...new Set([...lined, ...gamesOn(date)])].sort((a, b) => String(gameOf(a).start).localeCompare(String(gameOf(b).start)));
    const gids = cbb ? every.filter((g) => lined.has(g)) : every, bare = cbb ? every.filter((g) => !lined.has(g)) : [];   // college: only some games get props
    if (P.game && !gids.includes(P.game)) P.game = "";
    const clock = (g) => (g.final ? "Final" : g.state === "in" ? "Live" : new Date(g.start).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }));
    let h = `<div class="gmb" id="gmb"><div class="dayseg">${DAYS.map(([o, l]) => `<button data-pday="${o}" class="${P.day === o ? "on" : ""}">${l}<span>${fmtDate(dayET(o))}</span></button>`).join("")}</div>`;
    h += `<div class="gamebar"><button class="gchip ${P.game ? "" : "on"}" data-pgid="${esc(P.game)}"><b>All games</b><span class="small">${gids.length} game${gids.length === 1 ? "" : "s"}</span></button>${gids.map((id) => { const g = gameOf(id); return `<button class="gchip ${P.game === id ? "on" : ""}" data-pgid="${esc(id)}"><b>${esc(gLabel(id))}</b><span class="small"><i class="gsp">${spread(g, id)}</i> ${esc(clock(g))}</span></button>`; }).join("")}</div>`;
    h += `<div class="gmb-bar"><div class="gmb-tabs" role="group" aria-label="Market">${tabs().length < 2 ? "" : tabs().map((x) => `<button type="button" class="${x === t ? "on" : ""}" data-gbt="${x.mk}">${x.label}</button>`).join("")}</div><input type="search" id="gmb-q" placeholder="Search player" aria-label="Search player" value="${esc(P.q)}"></div><div class="gmb-games">`;
    for (const gid of gids.filter((x) => !P.game || x === P.game)) {
      const g = gameOf(gid), list = all.filter((r) => r.gid === gid && r.l.line != null).map((r) => info(r, t)).sort((a, b) => b.now - a.now);
      const ts = list.flatMap((o) => o.hist.map((p) => p.t)).filter(Boolean), t0 = ts.length ? Math.min(...ts) : 0, t1 = ts.length ? Math.max(...ts) : 0;
      h += `<section class="gmb-game"><div class="gmb-gh"><b>${esc(gLabel(gid))}</b>${g.state === "in" ? `<span class="live">● ${esc(g.status || "Live")}</span>` : `<span>${esc(clock(g))}</span>`}${g.final || g.state === "in" ? `<span>${g.as ?? ""}–${g.hs ?? ""}</span>` : ""}${cbb ? `<span class="gmb-cx">${window.DIME_CBB.head(gid)}</span>` : spread(g) ? `<span>${spread(g)}</span>` : ""}</div>`;
      for (const tm of [g.away, g.home, ""]) {
        const mine = list.filter((o) => (tm ? o.p.team === tm : ![g.away, g.home].includes(o.p.team)));
        if (mine.length) h += `<div class="gmb-team" data-t="${esc(tm)}">${teamHead(tm || "Other", tm === g.home ? g.away : tm ? g.home : "", t, date)}${mine.map((o) => row(o, t, t0, t1)).join("")}</div>`;
      }
      if (!list.length) h += `<p class="muted small gmb-none">${linesDueText(gid)}</p>`;
      h += `</section>`;
    }
    return h + `</div>${every.length ? "" : `<p class="muted pad">No ${cbb ? "Power 4 " : ""}games on ${fmtDate(date)}.</p>`}<p class="muted pad" id="gmb-nomatch" hidden>No player with a line matches.</p>${bare.length && !P.game ? window.DIME_CBB.bareHtml(bare) : ""}</div>`;
  }
  function filter(root) {
    const q = P.q.trim().toLowerCase();
    root.querySelectorAll(".gmb-r").forEach((a) => { a.hidden = !!q && !a.dataset.q.includes(q); });
    for (const s of [".gmb-team", ".gmb-game"]) root.querySelectorAll(s).forEach((el) => { el.hidden = !!q && !el.querySelector(".gmb-r:not([hidden])"); });
    root.querySelector("#gmb-nomatch").hidden = !q || !!root.querySelector(".gmb-r:not([hidden])");
  }
  // Background glow: the color of the team on screen, the player's team on a player page, blue elsewhere.
  function glow() {
    let team = "";
    const teams = document.querySelectorAll(".gmb-team"), edge = window.innerHeight * 0.4, pg = document.querySelector(".mp-h .muted");
    if (teams.length) { team = teams[0].dataset.t; for (const x of teams) { if (x.getBoundingClientRect().top > edge) break; team = x.dataset.t; } }
    else if (pg) team = pg.textContent.split("·")[0].trim();
    const c = MODE === "cbb" ? teamGlow(team) : COLOR[team];
    document.documentElement.style.setProperty("--glow", c || "#2f6fe0");
  }
  function bind() {
    const root = document.getElementById("gmb"); if (!root) return;
    root.querySelectorAll("[data-gbt]").forEach((b) => b.addEventListener("click", () => { GB.mk = b.dataset.gbt; render(); }));
    root.querySelectorAll(".gmb-r").forEach((a) => a.addEventListener("click", () => { GB.y = window.scrollY; }));
    root.querySelector("#gmb-q").addEventListener("input", (e) => { P.q = e.target.value; filter(root); });
    filter(root);
    if (GB.y != null) { const y = GB.y; GB.y = null; setTimeout(() => window.scrollTo(0, y), 0); }     // back from a player page: same spot
  }
  new MutationObserver(glow).observe(document.getElementById("app"), { childList: true });
  let due = false;
  window.addEventListener("scroll", () => { document.body.classList.toggle("scrolled", window.scrollY > 8); if (!due) { due = true; requestAnimationFrame(() => { due = false; glow(); }); } }, { passive: true });
  window.DIME_BOARD = { view, bind };
})();
