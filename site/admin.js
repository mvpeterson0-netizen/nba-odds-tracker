"use strict";
// Admin page (#/admin, linked from Account for admins): Dime's traffic and the people using it. Read-only.
// Anyone can open the address, but the database (supabase/002_dime_admin.sql) answers only accounts in Stix's admins table.
(function () {
  const ACC = window.DIME_ACCOUNT; if (!ACC) return;
  const S = { days: 7, mine: false, t: null, users: null, err: "", loading: false, key: "", sel: null, act: null, actErr: "", admin: null, uid: null };
  const SCREEN = { board: "Board", results: "Results", signals: "Signals", defense: "Defense", player: "Player page", picks: "My picks", account: "Account", admin: "Admin", log: "Log", guide: "Guide", game: "Game", team: "Team page", teams: "Teams", players: "Players", rundown: "Rundown" };
  const TAP = { pick: "Pick Over/Under", pick_remove: "Remove a pick", signals_save: "Save signal plays", bet_fd: "Bet on FanDuel", bet_dk: "Bet on DraftKings", signal_tile: "Signal tile", tab: "Bottom tab", mode: "NBA / CBB switch", signin_start: "Backup sign-in" };
  const PLAT = { iphone: "iPhone", ipad: "iPad", android: "Android", desktop: "Computer", unknown: "Unknown" };
  const screen = (n) => (n.startsWith("cbb_") ? `CBB ${n === "cbb_board" ? "Slate" : SCREEN[n.slice(4)] || n.slice(4)}` : SCREEN[n] || n);
  const num = (n) => Number(n || 0).toLocaleString("en-US");
  const dur = (s) => { s = Math.round(Number(s) || 0); const m = Math.floor(s / 60); return s < 60 ? `${s}s` : m < 60 ? `${m}m` : `${Math.floor(m / 60)}h ${m % 60}m`; };
  const when = (t) => (t ? new Date(t).toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "—");
  const md = (d) => `${Number(d.slice(5, 7))}/${Number(d.slice(8, 10))}`;
  const player = (id) => { const p = D.props && D.props.players[id]; return p ? `${p.name}${p.team ? ` (${p.team})` : ""}` : `Player ${id}`; };
  const what = (e) => {
    const d = e.detail || "";
    if (e.kind === "view") return `${screen(e.name)}${d ? `: ${e.name === "player" ? player(d) : d}` : ""}`;
    if (e.name === "pick") { const [s, mk, id] = d.split("|"); const m = ((D.props && D.props.markets) || []).find((x) => x.id === mk); return `Picked ${s === "o" ? "Over" : "Under"} ${m ? m.label : mk}: ${player(id)}`; }
    return `Tapped ${TAP[e.name] || e.name}${d ? `: ${d}` : ""}`;
  };
  const rpc = (name, body = {}) => ACC.db(`/rest/v1/rpc/${name}`, { method: "POST", body });
  const open = () => /^#\/admin\b/.test(location.hash);
  const redraw = () => { if (open()) { const y = window.scrollY; render(); window.scrollTo(0, y); } };
  const plain = (r) => (r.status === 404 ? "The admin setup script hasn't been run yet (supabase/002_dime_admin.sql)." : /not allowed|permission/i.test(r.error) ? "This account isn't an admin." : r.error);

  async function load() {
    const key = `${ACC.user().id}|${S.days}|${S.mine}`; S.key = key; S.loading = true; S.err = "";
    const [t, u] = await Promise.all([rpc("dime_admin_traffic", { p_days: S.days, p_include_admins: S.mine }), rpc("dime_admin_users")]);
    if (S.key !== key) return;                       // a newer choice is loading
    S.loading = false;
    if (t.ok && u.ok) { S.t = t.data; S.users = u.data || []; } else { S.t = S.users = null; S.err = plain(t.ok ? u : t); }
    redraw();
  }
  async function pickUser(id) {
    S.sel = S.sel === id ? null : id; S.act = null; S.actErr = ""; redraw();
    if (!S.sel) return;
    const r = await rpc("dime_admin_user_activity", { p_user: id });
    if (S.sel !== id) return;
    if (r.ok) S.act = r.data || []; else S.actErr = plain(r);
    redraw();
  }

  const stat = (l, v, sub) => `<div class="pk-stat"><span>${l}</span><b>${v}</b>${sub ? `<span>${sub}</span>` : ""}</div>`;
  const panel = (title, body) => `<div class="panel"><h3>${title}</h3><div class="body">${body}</div></div>`;
  const table = (head, rows) => (rows.length ? `<table class="ad-t"><thead><tr>${head.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table>` : `<p class="muted small">None yet.</p>`);
  function chart(days) {
    const max = Math.max(1, ...days.map((d) => d.visitors)), step = Math.ceil(days.length / 7), n = days.length, peak = days.findIndex((d) => d.visitors === max);
    return `<div class="ad-bars">${days.map((d, i) => `<div class="ad-bar" title="${md(d.day)}: ${d.visitors} visitors, ${d.views} screens"><span>${n <= 7 || i === peak ? d.visitors || "" : ""}</span><i style="height:${(74 * d.visitors) / max}px"></i><em>${(n - 1 - i) % step ? "" : md(d.day)}</em></div>`).join("")}</div>`;
  }
  function userRow(u) {
    const on = S.sel === u.user_id;
    const act = !on ? "" : S.actErr ? `<p class="small pk-err" role="alert">${esc(S.actErr)}</p>` : !S.act ? `<p class="muted small">Loading…</p>` :
      S.act.length ? `<ul class="ad-act small">${S.act.map((e) => `<li><span class="muted">${when(e.at)}</span> ${esc(what(e))}${e.secs ? ` <span class="muted">${dur(e.secs)}</span>` : ""}</li>`).join("")}</ul>` : `<p class="muted small">No activity recorded.</p>`;
    return `<div class="ad-user"><button type="button" data-aduser="${esc(u.user_id)}" aria-expanded="${on}"><b>${esc(u.email)}</b>${u.is_admin ? ` <span class="muted">admin</span>` : ""}<br>
      <span class="small muted">Last active ${when(u.last_active)} · ${num(u.picks)} ${Number(u.picks) === 1 ? "pick" : "picks"} · ${num(u.views)} screens · ${dur(u.secs)}${u.age_confirmed ? "" : " · 21+ not confirmed"}</span></button>${act}</div>`;
  }
  function view() {
    const g = ACC.gate("Sign in with an admin account."); if (g) return g;
    if (S.key !== `${ACC.user().id}|${S.days}|${S.mine}`) { if (!S.key.startsWith(ACC.user().id)) { S.t = S.users = S.sel = null; } load(); }
    const t = S.t, head = `<h2>Admin</h2><div class="ad-ctl">${[7, 30, 90].map((d) => `<button type="button" data-addays="${d}" class="${S.days === d ? "on" : ""}" aria-pressed="${S.days === d}">${d} days</button>`).join("")}
      <button type="button" id="ad-refresh" ${S.loading ? "disabled" : ""}>${S.loading ? "Loading…" : "Refresh"}</button><label class="small"><input type="checkbox" id="ad-mine" ${S.mine ? "checked" : ""}> Include my visits</label></div>`;
    if (S.err) return `<div class="pk-page">${head}<p class="pk-err" role="alert">${esc(S.err)}</p></div>`;
    if (!t) return `<div class="pk-page">${head}</div>`;
    return `<div class="pk-page">${head}
      <div class="pk-stats">${stat("Visitors", num(t.visitors), `${num(t.signed_in)} signed in`)}${stat("Screens opened", num(t.views))}${stat("Time in app", dur(t.secs))}${stat("Picks saved", num(t.picks), `by ${num(t.pickers)} ${t.pickers === 1 ? "person" : "people"}`)}</div>
      ${panel("Visitors per day", chart(t.per_day))}
      ${panel(`People signed in to Dime (${S.users.length}, all time)`, S.users.map(userRow).join("") || `<p class="muted small">No one yet.</p>`)}
      ${panel("Screens", table(["Screen", "Visitors", "Opens", "Time"], t.screens.map((s) => [esc(screen(s.name)), num(s.visitors), num(s.views), dur(s.secs)])))}
      ${panel("Buttons", table(["Button", "Visitors", "Taps"], t.taps.map((s) => [esc(TAP[s.name] || s.name), num(s.visitors), num(s.count)])))}
      ${panel("NBA players opened most", table(["Player", "Visitors", "Opens"], t.players.map((p) => [`<a href="#/player/${encodeURIComponent(p.id)}">${esc(player(p.id))}</a>`, num(p.visitors), num(p.views)])))}
      ${panel("College teams opened most", table(["Team", "Visitors", "Opens"], t.teams.map((p) => [`<a href="#/cbb/team/${encodeURIComponent(p.id)}">${esc(p.id)}</a>`, num(p.visitors), num(p.views)])))}
      ${panel("Devices", table(["Device", "Visitors"], t.platforms.map((p) => [`${esc(PLAT[p.platform] || p.platform)}${p.home_screen ? ", home screen app" : ""}`, num(p.visitors)])))}
      <p class="muted small">A visitor is one browser, so one person on a phone and a laptop counts twice. Days are Central time. Counting began January 1, 2027.</p></div>`;
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest && e.target.closest("[data-addays],[data-aduser],#ad-refresh"); if (!b) return;
    if (b.dataset.aduser) return void pickUser(b.dataset.aduser);
    if (b.dataset.addays) S.days = Number(b.dataset.addays); else S.key = ACC.user().id;      // refresh: same choice, load again
    redraw();
  });
  document.addEventListener("change", (e) => { if (e.target.id === "ad-mine") { S.mine = e.target.checked; redraw(); } });

  // The Account page shows its Admin link only once the database says this account is an admin.
  async function check() {
    const u = ACC.user(); if (!u || !ACC.ready()) { S.uid = S.admin = null; return; }
    if (S.uid === u.id) return;
    S.uid = u.id; S.admin = null;
    const r = await rpc("is_admin"); if (S.uid !== u.id) return;
    S.admin = r.ok && r.data === true;
    if (S.admin && /^#\/(cbb\/)?account/.test(location.hash) && typeof render === "function") render();
  }
  ACC.onChange(check); check();
  window.DIME_ADMIN = { view, isAdmin: () => !!S.admin && !!ACC.user() && S.uid === ACC.user().id };
})();
