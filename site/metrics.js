"use strict";
// College metric names: one place for the short label, what it means and how it is measured.
// Any [data-m] button opens a pop-up with that, plus a plot of every Division I team. Team numbers come from cbb_scout.json.
(function () {
  // key: [label, name, what it is, how it's measured, higher is better (null = style), decimals, source]
  const M = {
    ppg: ["PPG", "Points per game", "Points scored per game.", "Total points ÷ games.", 1, 1, "s"],
    opp_ppg: ["Opp PPG", "Opponent points per game", "Points allowed per game.", "Opponents' total points ÷ games.", 0, 1, "s"],
    efg: ["eFG%", "Effective field goal percentage", "Shooting, with threes counted for their extra point. 50% on twos and 33% on threes both come out to 50%.", "(FG made + half of threes made) ÷ FG attempts.", 1, 1, "s"],
    d_efg: ["Opp eFG%", "Opponent effective field goal percentage", "How well opponents shoot against this team, with threes counted for their extra point.", "Opponents' (FG made + half of threes made) ÷ FG attempts.", 0, 1, "s"],
    tov: ["TO%", "Turnover percentage", "How often a team loses the ball.", "Turnovers per 100 plays that end in a shot, free throws or a turnover.", 0, 1, "s"],
    d_tov: ["Opp TO%", "Opponent turnover percentage", "How often opponents lose the ball against this team.", "Opponents' turnovers per 100 of their plays.", 1, 1, "s"],
    orb: ["OREB%", "Offensive rebound percentage", "Share of a team's own misses it gets back.", "Offensive rebounds ÷ (own offensive rebounds + opponents' defensive rebounds).", 1, 1, "s"],
    drb: ["DREB%", "Defensive rebound percentage", "Share of opponents' misses it grabs.", "Defensive rebounds ÷ (own defensive rebounds + opponents' offensive rebounds).", 1, 1, "s"],
    ftr: ["FT rate", "Free throw rate", "How often a team gets to the line. It counts attempts, not makes, so it is not FT%.", "Free throw attempts per 100 FG attempts.", 1, 1, "s"],
    d_ftr: ["Opp FT rate", "Opponent free throw rate", "How often opponents get to the line against this team.", "Opponents' free throw attempts per 100 FG attempts.", 0, 1, "s"],
    tpar: ["3PA%", "Three-point attempt share", "How much of a team's shooting comes from three. A style, not good or bad.", "Three-point attempts ÷ FG attempts.", null, 1, "s"],
    adjoe: ["AdjO", "Adjusted offense", "Points scored per 100 possessions against an average defense. Unlike PPG, a slow pace or an easy schedule doesn't change it.", "Barttorvik rating, all of Division I.", 1, 1, "t"],
    adjde: ["AdjD", "Adjusted defense", "Points allowed per 100 possessions against an average offense. Lower is better.", "Barttorvik rating, all of Division I.", 0, 1, "t"],
    adjt: ["Pace", "Adjusted tempo", "Possessions per 40 minutes. A style, not good or bad.", "Barttorvik rating, adjusted for opponents' pace.", null, 1, "t"],
    barthag: ["T-Rank", "Barttorvik overall rating", "The chance of beating an average Division I team on a neutral court.", "Built from AdjO and AdjD. ▲ and ▼ on a team page show places moved in the past week.", 1, 3, "t"],
    net: ["Net", "Net rating", "Points better than an average Division I team per 100 possessions.", "Barttorvik's AdjO minus AdjD, so it accounts for schedule.", 1, 1, "t"],
    ts: ["TS%", "True shooting percentage", "Scoring efficiency with threes and free throws included. Around 55% is solid; 60% is excellent.", "Points ÷ (2 × (FG attempts + 0.44 × FT attempts)).", 1, 0, ""],
    min: ["MIN", "Minutes per game", "Average minutes in games played.", "", 1, 0, ""],
    fg: ["FG", "Field goals", "Shots made and attempted, threes included and free throws left out. FGA is attempts only.", "", 1, 0, ""],
    avg: ["v avg", "Points against own average", "Points in this game minus the player's PPG going into it. Blank until a player has three earlier games.", "", 1, 0, ""],
  };
  const tag = (k, txt) => (M[k] ? `<button type="button" class="mt" data-m="${k}">${esc(txt || M[k][0])}</button>` : esc(txt || k));
  const fmt = (k, v) => (v == null ? "—" : Number(v).toFixed(M[k][5]));
  // Every Division I team, as {id, abbr, name, conf, net, adjoe, …}. Built once from cbb_scout.json's compact rows.
  function us() {
    const d = (D.cbb_scout || {}).d1;
    if (!d) return [];
    return d._r || (d._r = d.t.map((r) => { const o = { id: r[0], abbr: r[1], name: r[2], conf: r[3] }; d.k.forEach((k, i) => { o[k] = r[4 + i]; }); return o; }));
  }
  const find = (ab) => { const t = ((D.cbb_teams || {}).teams || []).find((x) => x.abbr === ab); return t && us().find((r) => r.id === String(t.id)); };
  function rank(r, k) {
    if (!r || r[k] == null) return null;
    const hi = M[k][4] !== 0;
    return 1 + us().filter((x) => x[k] != null && (hi ? x[k] > r[k] : x[k] < r[k])).length;
  }
  const count = (k) => us().filter((x) => x[k] != null).length;

  // ---------- the plot: one dot per team, the tapped metric across, overall quality (Net) up. Right and up are always better ----------
  const W = 360, HT = 330, L = 34, RT = 10, TP = 12, BT = 36;
  const nice = (lo, hi) => { const raw = (hi - lo) / 5, p = 10 ** Math.floor(Math.log10(raw)), st = [1, 2, 5, 10].map((x) => x * p).find((x) => x >= raw), o = []; for (let v = Math.ceil(lo / st) * st; v <= hi + 1e-9; v += st) o.push(Math.round(v * 1e6) / 1e6); return o; };
  const sgn = (k, v) => (k === "net" && v > 0 ? "+" : "") + fmt(k, v).replace("-", "\u2212");
  const axes = (k) => (k === "barthag" || k === "net" ? ["adjoe", "adjde"] : [k, "net"]);      // the overall number itself: show the offense and defense behind it
  function geo(k) {
    const [x, y] = axes(k), pts = us().filter((t) => t[x] != null && t[y] != null);
    const sc = (m, a, b) => { const v = pts.map((t) => t[m]), lo = Math.min(...v), hi = Math.max(...v), pad = (hi - lo || 1) * 0.04, f = M[m][4] === 0, l = lo - pad, h = hi + pad; return { t: nice(l, h), avg: v.reduce((s, n) => s + n, 0) / v.length, at: (n) => a + (b - a) * (f ? (h - n) / (h - l) : (n - l) / (h - l)) }; };
    return { x, y, pts, sx: sc(x, L, W - RT), sy: sc(y, HT - BT, TP) };
  }
  function chart(k, me) {
    if (!M[k][6] || !us().length) return "";
    const { x, y, pts, sx, sy } = geo(k), mine = me.map(find).filter((t) => t && pts.includes(t)), X = (t) => sx.at(t[x]), Y = (t) => sy.at(t[y]);
    if (!pts.length) return "";
    const grid = sx.t.map((v) => `<line x1="${sx.at(v)}" x2="${sx.at(v)}" y1="${TP}" y2="${HT - BT}"/><text x="${sx.at(v)}" y="${HT - BT + 14}" text-anchor="middle">${v}</text>`).join("") + sy.t.map((v) => `<line x1="${L}" x2="${W - RT}" y1="${sy.at(v)}" y2="${sy.at(v)}"/><text x="${L - 5}" y="${sy.at(v) + 4}" text-anchor="end">${y === "net" && v > 0 ? "+" : ""}${String(v).replace("-", "\u2212")}</text>`).join("");
    const avg = `<path class="av" d="M${sx.at(sx.avg)} ${TP}V${HT - BT}M${L} ${sy.at(sy.avg)}H${W - RT}"/>`;
    // Names: the tapped teams always, then the teams at the edges and the Iowa schools where there is room.
    const by = (f) => pts.reduce((a, b) => (f(b) > f(a) ? b : a)), boxes = [], tags = [];
    const hit = (b) => boxes.some((c) => b[0] < c[2] && b[2] > c[0] && b[1] < c[3] && b[3] > c[1]);
    for (const t of mine) boxes.push([X(t) - 6, Y(t) - 6, X(t) + 6, Y(t) + 6]);
    for (const t of new Set([...mine, by(X), by((t) => -X(t)), by((t) => -Y(t)), by(Y), ...["ISU", "IOWA"].map(find).filter((t) => pts.includes(t))])) {
      const on = mine.includes(t), w = t.abbr.length * (on ? 8.6 : 7.2) + 2, h = on ? 14 : 12, px = X(t), py = Y(t), g = on ? 8 : 6;
      const at = [[px + g, py - h / 2], [px - g - w, py - h / 2], [px - w / 2, py - g - h], [px - w / 2, py + g]].map(([l, u]) => [l, u, l + w, u + h]).find((b) => b[0] >= L && b[2] <= W && b[1] >= 0 && b[3] <= HT - BT && !hit(b));
      if (!at) continue;
      boxes.push(at); tags.push(`<text class="${on ? "nm me" : "nm"}" x="${at[0] + 1}" y="${at[3] - 2}">${esc(t.abbr)}</text>`);
    }
    const dot = (t, c, r) => `<circle class="${c}" cx="${X(t).toFixed(1)}" cy="${Y(t).toFixed(1)}" r="${r}"/>`;
    const better = M[x][4] == null ? "" : M[x][4] ? ", better →" : ", lower is better →";
    return `<div class="mt-p" data-k="${k}"><div class="mt-r" aria-live="polite">${mine.length ? mine.map((t) => read(t, k)).join("") : `<span class="muted">Tap a dot</span>`}</div>
      <svg viewBox="0 0 ${W} ${HT}" role="img" aria-label="${esc(M[x][1])} against ${esc(M[y][1])} for ${pts.length} Division I teams"><g class="gr">${grid}</g>${avg}${pts.filter((t) => !mine.includes(t)).map((t) => dot(t, "d", 3)).join("")}${mine.map((t) => dot(t, "me", 6)).join("")}<circle class="pick" r="7" cx="-20" cy="-20"/>${tags.join("")}
      <text class="ax" x="${W - RT}" y="${HT - 5}" text-anchor="end">${esc(M[x][0])}${better}</text><text class="ax" x="${L + 4}" y="${TP + 2}">↑ ${y === "net" ? "Net, better team" : `${esc(M[y][0])}, lower is better`}</text></svg></div>`;
  }
  // One team's line above the plot: name, the metric and Net, each with its national rank.
  function read(t, k) {
    const one = (m) => `<span>${esc(M[m][0])} <b>${sgn(m, t[m])}</b> <small>#${rank(t, m)} of ${count(m)}</small></span>`, page = ((D.cbb_scout || {}).teams || {})[t.abbr] && find(t.abbr) === t;
    return `<div>${page ? `<a href="#/cbb/team/${encodeURIComponent(t.abbr)}">${esc(t.name)}</a>` : `<strong>${esc(t.name)}</strong>`}${axes(k).map(one).join("")}</div>`;
  }
  function tap(e, el) {
    const svg = el.querySelector("svg"), r = svg.getBoundingClientRect(), s = W / r.width, px = (e.clientX - r.left) * s, py = (e.clientY - r.top) * s, k = el.dataset.k, { x, y, pts, sx, sy } = geo(k);
    let best = null, bd = 28 * 28;                                     // the nearest dot within a fingertip
    for (const t of pts) { const d = (sx.at(t[x]) - px) ** 2 + (sy.at(t[y]) - py) ** 2; if (d < bd) { bd = d; best = t; } }
    if (!best) return;
    const p = el.querySelector(".pick"); p.setAttribute("cx", sx.at(best[x])); p.setAttribute("cy", sy.at(best[y]));
    el.querySelector(".mt-r").innerHTML = read(best, k);
  }
  let last = null;
  function close() { const el = document.getElementById("mt-sheet"); if (el) { el.remove(); document.body.style.overflow = ""; if (last && last.isConnected) last.focus(); } }
  function open(k, me, from) {
    close(); last = from;
    const m = M[k], asof = ((D.cbb_teams || {}).torvik || {}).asof, el = document.createElement("div");
    el.id = "mt-sheet";
    el.innerHTML = `<div class="mt-box" role="dialog" aria-modal="true" aria-labelledby="mt-h"><button type="button" class="mt-x" aria-label="Close">✕</button><h3 id="mt-h">${esc(m[0])}</h3><p class="mt-n">${esc(m[1])}</p><p>${esc(m[2])}</p>${m[3] ? `<p class="muted">${esc(m[3])}${m[6] === "t" && asof ? ` Updated ${fmtDate(asof)}.` : ""}</p>` : ""}${chart(k, me)}</div>`;
    document.body.append(el); document.body.style.overflow = "hidden";
    el.addEventListener("click", (e) => { if (e.target === el || e.target.closest(".mt-x") || e.target.closest("a")) close(); });
    el.querySelector(".mt-x").focus({ preventScroll: true });
    const plot = el.querySelector(".mt-p");
    if (plot) { const svg = plot.querySelector("svg"); svg.addEventListener("click", (e) => tap(e, plot)); svg.addEventListener("pointermove", (e) => { if (e.pointerType === "mouse" || e.buttons) tap(e, plot); }); }
  }
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  window.addEventListener("hashchange", close);
  // Which teams to light up: the nearest [data-teams], e.g. data-teams="ISU,ARIZ".
  function bind() {
    document.querySelectorAll("[data-m]").forEach((b) => { if (b.dataset.on) return; b.dataset.on = "1"; b.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); const s = b.closest("[data-teams]"); open(b.dataset.m, s ? s.dataset.teams.split(",") : [], b); }); });
  }
  const keys = () => ["adjoe", "adjde", "adjt", "efg", "d_efg", "tov", "d_tov", "orb", "drb", "ftr", "d_ftr", "tpar"].map((k) => tag(k)).join(" ");
  window.DIME_METRICS = { M, tag, fmt, bind, keys, find, rank, count };
})();
