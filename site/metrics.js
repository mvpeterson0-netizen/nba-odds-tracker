"use strict";
// College metric names: one place for the short label, what it means and how it is measured.
// Any [data-m] button opens a pop-up with that, plus a chart of every Power 4 team. Team numbers come from cbb_teams.json.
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
    ts: ["TS%", "True shooting percentage", "Scoring efficiency with threes and free throws included. Around 55% is solid; 60% is excellent.", "Points ÷ (2 × (FG attempts + 0.44 × FT attempts)).", 1, 0, ""],
    min: ["MIN", "Minutes per game", "Average minutes in games played.", "", 1, 0, ""],
    fg: ["FG", "Field goals", "Shots made and attempted, threes included and free throws left out. FGA is attempts only.", "", 1, 0, ""],
    avg: ["v avg", "Points against own average", "Points in this game minus the player's PPG going into it. Blank until a player has three earlier games.", "", 1, 0, ""],
  };
  const tag = (k, txt) => (M[k] ? `<button type="button" class="mt" data-m="${k}">${esc(txt || M[k][0])}</button>` : esc(txt || k));
  const fmt = (k, v) => (v == null ? "—" : Number(v).toFixed(M[k][5]));
  const val = (t, k) => { const x = M[k][6] === "t" ? t.tv : t.season; return x ? x[k] : null; };
  function chart(k, me) {
    if (!M[k][6]) return "";
    const hi = M[k][4] !== 0, ts = ((D.cbb_teams || {}).teams || []).filter((t) => ["ACC", "Big 12", "Big Ten", "SEC"].includes(t.conf) && t.season && t.season.g >= 5 && val(t, k) != null).sort((a, b) => (hi ? -1 : 1) * (val(a, k) - val(b, k)));
    if (!ts.length) return "";
    const vs = ts.map((t) => val(t, k)), lo = Math.min(...vs), rg = Math.max(...vs) - lo || 1;
    return `<h4>${M[k][4] == null ? "Every Power 4 team, high to low" : "Every Power 4 team, best first"}</h4><div class="mt-c">${ts.map((t, i) => `<a href="#/cbb/team/${encodeURIComponent(t.abbr)}" class="${me.includes(t.abbr) ? "me" : ""}"><small>${1 + vs.filter((v) => (hi ? v > vs[i] : v < vs[i])).length}</small><span>${esc(t.abbr)}</span><em><i style="width:${Math.round(8 + 92 * (vs[i] - lo) / rg)}%"></i></em><b>${fmt(k, vs[i])}</b></a>`).join("")}</div>`;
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
    const mine = el.querySelector(".me"), box = el.querySelector(".mt-c");
    if (mine) box.scrollTop = Math.max(0, mine.offsetTop - box.offsetTop - box.clientHeight / 2);
  }
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  window.addEventListener("hashchange", close);
  // Which teams to light up: the nearest [data-teams], e.g. data-teams="ISU,ARIZ".
  function bind() {
    document.querySelectorAll("[data-m]").forEach((b) => { if (b.dataset.on) return; b.dataset.on = "1"; b.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); const s = b.closest("[data-teams]"); open(b.dataset.m, s ? s.dataset.teams.split(",") : [], b); }); });
  }
  const keys = () => ["adjoe", "adjde", "adjt", "efg", "d_efg", "tov", "d_tov", "orb", "drb", "ftr", "d_ftr", "tpar"].map((k) => tag(k)).join(" ");
  window.DIME_METRICS = { M, tag, fmt, bind, keys };
})();
