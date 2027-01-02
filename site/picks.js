"use strict";
// My picks (NBA): save an Over or Under from a player page, or the checked plays on Signals. Saved to the signed-in account
// (dime_picks, supabase/001_dime_accounts.sql). The database refuses changes after tip, so the phone's clock doesn't matter.
// Every pick is 1 unit at the line and odds shown when it was saved. Results come from the same box scores as the rest of Dime:
// a player who didn't play is a void. College picks come later; the table is ready for them.
(function () {
  const ACC = () => window.DIME_ACCOUNT;
  const S = { picks: [], loaded: false, loading: false, err: "", uid: null, busy: new Set(), all: false };
  const LS_WANT = "dime_pending_pick", WANT_MS = 30 * 60000;      // a pick tapped before signing in is kept this long
  const SEL = "select=game_id,subject_id,subject_name,market,side,line,odds,book,source,picked_at";
  // This file runs before app.js, so a fast sign-in check can finish before D exists.
  const data = () => { try { return D.props; } catch { return null; } };
  const PR = () => data() || { games: {}, logs: {}, lines: {}, players: {}, markets: [] };
  const key = (p) => `${p.game_id}|${p.subject_id}|${p.market}`;
  const started = (gid) => { const g = PR().games[gid]; return !g || !g.start || g.final || g.state === "in" || new Date(g.start) <= new Date(); };
  const mine = (k) => S.picks.find((p) => key(p) === k);
  const mkOf = (id) => PR().markets.find((m) => m.id === id);
  const what = (p) => (p.market === "spread" ? `${Number(p.line) > 0 ? "+" : ""}${n1(Number(p.line))}` : `${p.side === "o" ? "Over" : "Under"} ${n1(Number(p.line))}`);
  const stat = (p) => (p.market === "spread" ? "Spread" : p.market === "total" ? "Total" : (mkOf(p.market) || {}).label || p.market);
  const title = (p) => `${p.subject_name} ${p.market === "spread" ? "" : stat(p) + " "}${what(p)}`;

  function grade(p) {
    const g = PR().games[p.game_id], line = Number(p.line);
    if (!g || !g.final) return { st: g && started(p.game_id) ? "live" : "open" };
    let act;
    if (p.market === "spread") act = (p.side === "home" ? 1 : -1) * (g.hs - g.as) + line;      // margin after the spread
    else if (p.market === "total") act = g.hs + g.as;
    else {
      const log = (PR().logs[p.subject_id] || []).find((r) => r.g === p.game_id);
      // No row yet: box scores can land a little after the final. After two days it means he wasn't in the game.
      if (!log) return Date.now() - new Date(g.start) > 48 * 3600000 ? { st: "void", why: "not in the box score" } : { st: "live", why: "waiting for the box score" };
      if (!log.p) return { st: "void", why: log.why || "did not play" };
      act = log[(mkOf(p.market) || {}).stat];
    }
    if (act == null || Number.isNaN(act)) return { st: "live", why: "waiting for the box score" };
    const d = p.market === "spread" ? act : p.side === "o" ? act - line : line - act;
    return { st: d > 0 ? "win" : d < 0 ? "loss" : "push", act: p.market === "spread" ? null : act };
  }
  const units = (p, st) => (st === "win" ? (p.odds > 0 ? p.odds / 100 : 100 / -p.odds) : st === "loss" ? -1 : 0);
  function tally(list) {
    const t = { win: 0, loss: 0, push: 0, void: 0, u: 0, usd: 0 };
    for (const { p, g } of list) { t[g.st]++; const u = units(p, g.st); t.u += u; t.usd += u * ACC().unitOn(p.picked_at); }
    t.roi = t.win + t.loss + t.push ? (100 * t.u) / (t.win + t.loss + t.push) : null;
    return t;
  }

  // ---------- saving ----------
  const PAGES = /^#\/(picks|player|signals|account)\b/;
  function redraw() {
    if (!PAGES.test(location.hash) || /^#\/account/.test(location.hash) || !data()) return;
    const y = window.scrollY; render(); window.scrollTo(0, y);
  }
  async function load() {
    if (!ACC().ready() || S.loading) return;
    S.loading = true; const uid = ACC().user().id;
    // 1000 rows is the database's page size, so read until a short page.
    let rows = [], r;
    do { r = await ACC().db(`/rest/v1/dime_picks?${SEL}&order=picked_at.desc,id&limit=1000&offset=${rows.length}`); if (r.ok) rows = rows.concat(r.data); } while (r.ok && r.data.length === 1000);
    S.loading = false;
    if (!ACC().ready() || ACC().user().id !== uid) return;
    if (r.ok) { S.picks = rows; S.loaded = true; S.uid = uid; S.err = ""; } else S.err = `Couldn't load your picks: ${r.error}`;
    redraw();
    if (r.ok) saveWanted();
  }
  async function save(list) {
    list = list.filter((p) => !started(p.game_id));
    if (!list.length) { S.err = "Not saved: the game has started."; redraw(); return false; }
    const ks = list.map(key); ks.forEach((k) => S.busy.add(k)); S.err = ""; redraw();
    const r = await ACC().db(`/rest/v1/dime_picks?on_conflict=user_id,game_id,subject_id,market&${SEL}`, { method: "POST", body: list, prefer: "resolution=merge-duplicates,return=representation" });
    ks.forEach((k) => S.busy.delete(k));
    if (r.ok && Array.isArray(r.data)) { const got = new Set(r.data.map(key)); S.picks = [...r.data, ...S.picks.filter((p) => !got.has(key(p)))]; }
    else S.err = `Not saved: ${r.error}`;
    redraw();
    return r.ok;
  }
  async function remove(k) {
    const p = mine(k); if (!p || S.busy.has(k)) return;
    S.busy.add(k); S.err = ""; redraw();
    const q = ["game_id", "subject_id", "market"].map((c) => `${c}=eq.${encodeURIComponent(p[c])}`).join("&");
    const r = await ACC().db(`/rest/v1/dime_picks?${q}`, { method: "DELETE", prefer: "return=representation" });
    S.busy.delete(k);
    if (r.ok && Array.isArray(r.data) && r.data.length) S.picks = S.picks.filter((x) => key(x) !== k);
    else S.err = `Not removed: ${r.error || "it may already be locked"}`;
    redraw();
  }
  // Signed out (or 21+ not confirmed yet): remember what was tapped, sign in, then save it and go back.
  function ask(list) {
    try { localStorage.setItem(LS_WANT, JSON.stringify({ list, back: location.hash, at: Date.now() })); } catch { /* they can tap again after signing in */ }
    ACC().clearNotes(); location.hash = "#/account";
  }
  function wanted() {
    try { const w = JSON.parse(localStorage.getItem(LS_WANT)); return w && Array.isArray(w.list) && w.list.length && Date.now() - w.at < WANT_MS ? w : null; } catch { return null; }
  }
  async function saveWanted() {
    if (!data()) return;                 // app.js calls ready() once the data is in
    const w = wanted();
    try { localStorage.removeItem(LS_WANT); } catch { /* ignore */ }
    if (!w) return;
    if (/^#\/account/.test(location.hash)) location.hash = /^#\/(player|signals)/.test(w.back) ? w.back : "#/picks";
    const fresh = w.list.filter((p) => { const m = mine(key(p)); return !(m && m.side === p.side); });
    if (fresh.length) await save(fresh);
  }
  const submit = (list) => (ACC().ready() ? save(list) : (ask(list), Promise.resolve(false)));

  // ---------- player page ----------
  // The line on offer is the one shown on the page. Estimated combo lines can't be picked: no book posted them.
  function offer(aid, mk, side) {
    const ms = PR().lines[aid] || {};
    const gid = Object.keys(ms).filter((g) => ms[g][mk] && !started(g)).sort((a, b) => String(PR().games[a].start).localeCompare(String(PR().games[b].start)))[0];
    const l = gid && ms[gid][mk];
    if (!l || l.est || l.line == null || aid.startsWith("n:")) return null;
    const odds = side === "o" ? l.op : l.up;
    return { game_id: gid, subject_id: aid, subject_name: PR().players[aid].name, market: mk, side, line: l.line, odds: odds == null ? null : Math.round(odds), book: l.book, source: "manual", line_captured_at: l.cap || null };
  }
  function box(aid, mk) {
    if (MODE !== "nba" || !ACC()) return "";
    const o = offer(aid, mk, "o"), u = offer(aid, mk, "u");
    if (!o) {      // after tip: show the locked pick for the latest game, if there is one
      const last = S.picks.filter((p) => p.subject_id === aid && p.market === mk && PR().games[p.game_id]).sort((a, b) => String(PR().games[b.game_id].start).localeCompare(String(PR().games[a.game_id].start)))[0];
      const g = last && grade(last);
      return g ? `<div class="pickbox"><span class="small">My pick ${mmdd(PR().games[last.game_id].date)}: <b>${esc(what(last))}</b> ${am(last.odds)} · ${g.st === "live" ? "locked" : LABEL[g.st]}${g.act != null ? `, finished with ${n1(g.act)}` : ""}</span></div>` : "";
    }
    const k = key(o), m = mine(k), busy = S.busy.has(k);
    const btn = (x) => { const on = m && m.side === x.side; return `<button type="button" class="pk-btn${on ? " on" : ""}" data-pick="${x.side}" data-aid="${esc(aid)}" data-mk="${esc(mk)}" aria-pressed="${!!on}" ${busy || (x.odds == null && !on) ? "disabled" : ""}>${on ? "✓ " : ""}${x.side === "o" ? "Over" : "Under"} ${n1(Number(on ? m.line : x.line))} <span class="muted">${on ? am(m.odds) : x.odds == null ? "" : am(x.odds)}</span></button>`; };
    const moved = m && Number(m.line) !== o.line ? ` The line is now ${n1(o.line)}.` : "";
    return `<div class="pickbox"><span class="betlbl">My pick</span><div class="pk-btns">${btn(o)}${btn(u)}</div>
      <span class="muted small">${busy ? "Saving…" : m ? `Saved at ${esc(bookShort(m.book))}. Tap again to remove it. Locks at tip.${moved}` : `${ACC().ready() ? "Tap to save" : "Sign in to save"} at ${esc(bookShort(o.book))}'s line. Locks at tip.`}</span>
      ${S.err ? `<p class="small pk-err" role="alert">${esc(S.err)}</p>` : ""}</div>`;
  }

  // ---------- Signals: save the checked plays ----------
  const SIG_MK = { pts: "player_points", reb: "player_rebounds", ast: "player_assists", fg3m: "player_threes" };
  function fromPlay(p) {
    const g = PR().games[p.gid];
    if (!g || started(p.gid) || p.line == null || p.price == null) return null;
    const base = { game_id: p.gid, line: p.line, odds: Math.round(p.price), book: p.book || null, source: "manual", line_captured_at: null };
    if (p.aid) return SIG_MK[p.mk] ? { ...base, subject_id: p.aid, subject_name: p.player, market: SIG_MK[p.mk], side: /^Over /.test(p.pick) ? "o" : "u" } : null;
    if (p.team) return p.team === g.home || p.team === g.away ? { ...base, subject_id: "spread", subject_name: p.team, market: "spread", side: p.team === g.home ? "home" : "away" } : null;
    return { ...base, subject_id: "total", subject_name: p.matchup, market: "total", side: /^Over /.test(p.pick) ? "o" : "u" };
  }
  let sigPlays = [];
  function signalButton(plays) {
    if (!ACC()) return "";
    sigPlays = plays.map(fromPlay).filter(Boolean);
    if (!sigPlays.length) return "";
    const same = (p) => { const m = mine(key(p)); return m && m.side === p.side; };
    const left = sigPlays.filter((p) => !same(p)), busy = sigPlays.some((p) => S.busy.has(key(p)));
    return `<button type="button" class="betbtn" data-pksig ${left.length && !busy ? "" : "disabled"}>${busy ? "Saving…" : left.length ? `Save ${left.length} to My picks` : "✓ In My picks"}</button>${S.err ? `<span class="small pk-err rl-fdnote" role="alert">${esc(S.err)}</span>` : ""}`;
  }

  // ---------- My picks page ----------
  const LABEL = { open: "Open", live: "In play", win: "Win", loss: "Loss", push: "Push", void: "Void" };
  function rowHtml({ p, g }) {
    const gm = PR().games[p.game_id], k = key(p), name = ["spread", "total"].includes(p.market) ? esc(p.subject_name) : `<a href="#/player/${encodeURIComponent(p.subject_id)}/${esc(p.market)}">${esc(p.subject_name)}</a>`;
    const u = units(p, g.st), when = gm ? (g.st === "open" ? fmtTime(gm.start) : mmdd(gm.date)) : "";
    return `<div class="pk-row"><div><b>${name}</b> ${esc(p.market === "spread" ? "" : stat(p))} <b>${esc(what(p))}</b> <span class="muted">${am(p.odds)} ${esc(bookShort(p.book || ""))}</span>
      <div class="small muted">${gm ? `${esc(gm.away)} @ ${esc(gm.home)} · ${esc(when)}` : ""}${g.act != null ? ` · finished with ${n1(g.act)}` : g.why ? ` · ${esc(g.why)}` : ""}</div></div>
      <div class="pk-end">${g.st === "open" ? `<button type="button" class="pk-del" data-pkdel="${esc(k)}" aria-label="Remove ${esc(title(p))}" ${S.busy.has(k) ? "disabled" : ""}>✕</button>`
        : `<span class="pk-res ${g.st}">${LABEL[g.st]}</span>${g.st === "win" || g.st === "loss" ? `<small class="${u > 0 ? "pk-up" : "pk-down"}">${sgn(u)}u</small>` : ""}`}</div></div>`;
  }
  const why = () => { const w = wanted(); return w ? `Sign in to save ${w.list.length === 1 ? title(w.list[0]) : `${w.list.length} picks`}.` : ""; };
  const SHOW = 50;
  function view() {
    const g0 = ACC().gate(why());
    if (g0) return g0;
    if (!S.loaded) return S.err ? `<p class="pk-err">${esc(S.err)}</p><button type="button" data-pkretry>Try again</button>` : `<p class="muted pad">Loading your picks…</p>`;
    const all = S.picks.map((p) => ({ p, g: grade(p) })), at = (x) => String((PR().games[x.p.game_id] || {}).start || "");
    const open = all.filter((x) => x.g.st === "open").sort((a, b) => at(a).localeCompare(at(b))), live = all.filter((x) => x.g.st === "live");
    const done = all.filter((x) => !["open", "live"].includes(x.g.st)).sort((a, b) => at(b).localeCompare(at(a)));
    const t = tally(done), tone = (v) => (v > 0 ? "pk-up" : v < 0 ? "pk-down" : "");
    const tile = (lab, v, cls = "") => `<div class="pk-stat"><span>${lab}</span><b class="${cls}">${v}</b></div>`;
    const sec = (h, xs) => (xs.length ? `<div class="panel"><h3>${h} (${xs.length})</h3><div class="body">${xs.map(rowHtml).join("")}</div></div>` : "");
    const usd = `${t.usd < 0 ? "−" : t.usd > 0 ? "+" : ""}$${Math.abs(t.usd).toFixed(2)}`;
    return `<div class="pk-page"><h2>My picks</h2>${S.err ? `<p class="small pk-err" role="alert">${esc(S.err)}</p>` : ""}
      ${done.length ? `<div class="pk-stats">${tile("Record", `${t.win}-${t.loss}${t.push ? `-${t.push}` : ""}`)}${tile("Units", sgn(t.u), tone(t.u))}${tile("ROI", t.roi == null ? "—" : `${sgn(t.roi)}%`, tone(t.u))}${tile("Profit", usd, tone(t.usd))}</div>` : ""}
      ${all.length ? "" : `<div class="panel"><div class="body"><p>No picks yet.</p><p class="muted small">Open a player from the <a href="#/board">Board</a> and tap Over or Under, or check plays on <a href="#/signals">Signals</a>.</p></div></div>`}
      ${sec("Open", open)}${sec("In play", live)}${sec("Settled", S.all ? done : done.slice(0, SHOW))}
      ${done.length > SHOW && !S.all ? `<button type="button" class="logmore" data-pkall>Show all ${done.length} settled picks</button>` : ""}
      <p class="muted small">Each pick is 1 unit at the line and odds saved with it. Picks lock at tip. If a player doesn't play, the pick is void. <a href="#/account">Account and unit size</a></p></div>`;
  }

  document.addEventListener("click", (e) => {
    const t = e.target.closest ? e.target : null; if (!t) return;
    let b;
    if ((b = t.closest("[data-pick]"))) {
      const p = offer(b.dataset.aid, b.dataset.mk, b.dataset.pick); if (!p) { redraw(); return; }
      const m = mine(key(p));
      if (m && m.side === p.side) remove(key(p)); else submit([p]);
    } else if (t.closest("[data-pksig]")) submit(sigPlays.filter((p) => { const m = mine(key(p)); return !(m && m.side === p.side); }));
    else if ((b = t.closest("[data-pkdel]"))) remove(b.dataset.pkdel);
    else if (t.closest("[data-pkretry]")) { S.err = ""; redraw(); load(); }
    else if (t.closest("[data-pkall]")) { S.all = true; redraw(); }
  });
  ACC().onChange(() => {
    const uid = ACC().ready() ? ACC().user().id : null;
    if (uid !== S.uid) { S.picks = []; S.loaded = false; S.err = ""; S.uid = null; }
    if (uid && !S.loaded) load();
    if (/^#\/(cbb\/)?(picks|account)/.test(location.hash) && data()) { const y = window.scrollY; render(); window.scrollTo(0, y); } else redraw();
  });
  // Picks made on another device show up when this one is looked at again.
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible" && S.loaded) load(); });
  window.DIME_PICKS = { box, signalButton, view, why, ready: () => { if (ACC().ready() && !S.loaded) load(); else if (S.loaded) saveWanted(); } };
})();
