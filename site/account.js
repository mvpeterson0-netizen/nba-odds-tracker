"use strict";
// Dime accounts: the same sign-in as Stix (one Supabase project for both apps; Michael, 2027-01-01). Ported from Stix's account.js.
// Google sign-in, 21+ check, unit size with a dated change log, sign out, delete account. Talks to Supabase directly (no library).
// Shared with Stix: the sign-in, the 21+ confirmation and the unit size. Kept apart: picks and usage (dime_* tables, supabase/).
// The publishable key and Google client id are public by design; the database's own rules decide what each user can read or change.
(function () {
  const PROD_URL = "https://hewbbugkbycdkazlwspq.supabase.co";
  const KEY = "sb_publishable_a_CTgL6PKT4kcUCc6CyJwg_AihMMe3G";
  const GOOGLE_CLIENT_ID = "37075527814-nfibome9bgopush7u6uhcbuh00nt2prt.apps.googleusercontent.com";
  const LS_SESSION = "dime_session";
  const HELP = { name: "1-800-MY-RESET", tel: "+18006973738", url: "https://www.ncpgambling.org/1-800-my-reset-national-problem-gambling-helpline-faq/" };
  const lsGet = (k) => { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } };
  const lsSet = (k, v) => { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, JSON.stringify(v)); } catch { /* storage blocked */ } };
  // Testing only: on localhost, ?supa=<url> points the app at a local stand-in instead of the real database.
  const LOCAL = location.hostname === "localhost" || location.hostname === "127.0.0.1";
  const BASE = (LOCAL && new URLSearchParams(location.search).get("supa")) || PROD_URL;

  const A = { session: lsGet(LS_SESSION), profile: null, log: null, msg: "", err: "", busy: false, confirmDelete: false, listeners: [] };
  const signedIn = () => !!(A.session && A.session.access_token);
  const user = () => (A.session ? A.session.user : null);
  const changed = () => A.listeners.forEach((f) => { try { f(); } catch (e) { console.error(e); } });

  function jwtPayload(t) {
    try { return JSON.parse(decodeURIComponent(escape(atob(t.split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))))); } catch { return {}; }
  }
  function saveSession(s) {
    if (!s || !s.access_token) { A.session = null; A.profile = null; A.log = null; lsSet(LS_SESSION, null); return; }
    const p = jwtPayload(s.access_token);
    A.session = { access_token: s.access_token, refresh_token: s.refresh_token, expires_at: Number(s.expires_at) || p.exp || 0,
      user: { id: (s.user && s.user.id) || p.sub, email: (s.user && s.user.email) || p.email || "" } };
    lsSet(LS_SESSION, A.session);
  }
  // The backup sign-in comes back with the session in the address (#access_token=...). Read it, then clear the address.
  (function landing() {
    const h = location.hash || "", qs = location.search || "", inHash = /access_token=|error_description=/.test(h);
    if (!inHash && !/error_description=/.test(qs)) return;
    const q = new URLSearchParams(inHash ? h.slice(1) : qs.slice(1));
    if (q.get("access_token")) saveSession({ access_token: q.get("access_token"), refresh_token: q.get("refresh_token"), expires_at: q.get("expires_at") });
    else A.err = `Sign-in didn't work: ${q.get("error_description")}. Please try again.`;
    try { history.replaceState(null, "", location.pathname + "#/account"); } catch { location.hash = "#/account"; }
  })();

  // ---------- requests ----------
  async function raw(path, { method = "GET", body, prefer, auth = true, timeoutMs = 15000 } = {}) {
    const headers = { apikey: KEY };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    if (prefer) headers.Prefer = prefer;
    if (auth && signedIn()) headers.Authorization = `Bearer ${A.session.access_token}`;
    const ac = new AbortController(), t = setTimeout(() => ac.abort(), timeoutMs);
    try {
      const r = await fetch(BASE + path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body), cache: "no-store", signal: ac.signal });
      const txt = await r.text();
      let data = null;
      try { data = txt ? JSON.parse(txt) : null; } catch { data = txt; }
      const error = r.ok ? "" : ((data && (data.msg || data.message || data.error_description || data.error)) || `Error ${r.status}`);
      return { ok: r.ok, status: r.status, data, error };
    } catch { return { ok: false, status: 0, data: null, error: "No connection. Check your internet and try again." }; }
    finally { clearTimeout(t); }
  }
  const expired = () => { saveSession(null); A.err = "You were signed out. Sign in again to see your picks."; changed(); };
  let refreshing = null;
  async function fresh() {
    if (!signedIn()) return false;
    if (A.session.expires_at - 60 > Date.now() / 1000) return true;
    refreshing = refreshing || (async () => {
      const r = await raw("/auth/v1/token?grant_type=refresh_token", { method: "POST", body: { refresh_token: A.session.refresh_token }, auth: false });
      if (r.ok) saveSession(r.data);
      else if (r.status >= 400 && r.status < 500 && r.status !== 429) expired();
      return r.ok;
    })().finally(() => { refreshing = null; });
    return refreshing;
  }
  async function db(path, opts = {}) {      // a database request as the signed-in user
    if (!(await fresh())) return { ok: false, status: signedIn() ? 0 : 401, data: null, error: signedIn() ? "No connection. Check your internet and try again." : "Not signed in." };
    const r = await raw(path, opts);
    if (r.status === 401) expired();
    return r;
  }
  function beacon(path, body, keepalive) {  // fire-and-forget, for usage counts (track.js)
    const headers = { apikey: KEY, "Content-Type": "application/json" };
    if (signedIn() && A.session.expires_at * 1000 > Date.now() + 60000) headers.Authorization = `Bearer ${A.session.access_token}`;
    try { return fetch(BASE + path, { method: "POST", headers, body: JSON.stringify(body), keepalive: !!keepalive, cache: "no-store" }).catch(() => null); }
    catch { return Promise.resolve(null); }
  }

  // ---------- sign in / out ----------
  // Main way: Google's own button on this page returns a signed token, which Supabase checks (audience and nonce).
  const G = { load: null, raw: "", hash: "", failed: false };
  function loadGoogle() {
    G.load = G.load || new Promise((resolve, reject) => {
      const s = document.createElement("script"), t = setTimeout(() => reject(new Error("timeout")), 8000);
      s.src = "https://accounts.google.com/gsi/client"; s.async = true;
      s.onload = () => { clearTimeout(t); window.google && window.google.accounts && window.google.accounts.id ? resolve() : reject(new Error("no gis")); };
      s.onerror = () => { clearTimeout(t); reject(new Error("load")); };
      document.head.appendChild(s);
    }).catch((e) => { G.failed = true; throw e; });
    return G.load;
  }
  const hex = (b) => Array.from(b, (x) => x.toString(16).padStart(2, "0")).join("");
  async function newNonce() {
    G.raw = hex(crypto.getRandomValues(new Uint8Array(32)));
    G.hash = hex(new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(G.raw))));
  }
  async function onCredential(resp) {
    if (!resp || !resp.credential) return;
    A.busy = true; A.err = ""; changed();
    const r = await raw("/auth/v1/token?grant_type=id_token", { method: "POST", body: { provider: "google", id_token: resp.credential, nonce: G.raw }, auth: false });
    A.busy = false; G.raw = G.hash = "";
    if (r.ok) { A.msg = ""; saveSession(r.data); await loadProfile(); }
    else A.err = `Google sign-in didn't work: ${r.error}. Please try again.`;
    changed();
  }
  async function mountGoogle() {
    const el = document.getElementById("ac-gis"), alt = document.getElementById("ac-google-wrap"), hint = document.getElementById("ac-alt-wrap");
    if (!el) return;
    const fallback = () => { el.hidden = true; alt.hidden = false; hint.hidden = true; };
    if (G.failed) return fallback();
    try {
      await loadGoogle();
      if (!G.hash) await newNonce();
      if (!document.body.contains(el)) return;
      window.google.accounts.id.initialize({ client_id: GOOGLE_CLIENT_ID, callback: onCredential, nonce: G.hash, ux_mode: "popup", itp_support: true });
      el.innerHTML = "";
      window.google.accounts.id.renderButton(el, { type: "standard", theme: "outline", size: "large", text: "continue_with", width: Math.min(360, Math.max(200, el.clientWidth || 320)) });
      hint.hidden = false;
    } catch { fallback(); }
  }
  // Backup way, if Google's button can't load: go to Google through Supabase and come back to landing() above.
  const redirectSignIn = () => { location.href = `${BASE}/auth/v1/authorize?provider=google&redirect_to=${encodeURIComponent(location.origin + location.pathname)}`; };
  async function signOut() {
    await raw("/auth/v1/logout?scope=local", { method: "POST" });     // local: stays signed in to Stix and on other devices
    saveSession(null); A.confirmDelete = false; A.err = ""; A.msg = "Signed out."; changed();
  }

  // ---------- profile ----------
  async function loadProfile() {
    if (!signedIn()) return;
    const r = await db(`/rest/v1/profiles?select=unit_size,age_confirmed_at&id=eq.${encodeURIComponent(user().id)}`);
    if (r.ok && Array.isArray(r.data)) { A.profile = r.data[0] || { unit_size: 10, age_confirmed_at: null }; await loadLog(); }
    else if (signedIn()) A.err = `Couldn't load your account: ${r.error}`;
    changed();
  }
  async function patchProfile(fields) {
    const r = await db(`/rest/v1/profiles?id=eq.${encodeURIComponent(user().id)}`, { method: "PATCH", body: fields, prefer: "return=representation" });
    const row = r.ok && Array.isArray(r.data) ? r.data[0] : null;
    if (row) { A.profile = row; A.err = ""; } else A.err = `Couldn't save: ${r.error || "no change saved"}`;
    return !!row;
  }
  // Unit change log, shared with Stix: one row per date the unit changed. A bet counts at the unit in effect the day it was placed.
  const BASE_DATE = "2000-01-01";           // the row holding the unit used before the first change
  const ymd = (t) => { const d = t ? new Date(t) : new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
  const unitSize = () => (A.profile && Number(A.profile.unit_size)) || 10;
  const hasLog = () => !!(A.log && A.log.length);
  function unitOn(t) {
    if (!hasLog()) return unitSize();
    const day = ymd(t);
    return Number(A.log.reduce((u, c) => (c.start_date <= day ? c.unit_size : u), A.log[0].unit_size));
  }
  async function loadLog() {
    const r = await db("/rest/v1/unit_changes?select=start_date,unit_size&order=start_date.asc");
    A.log = r.ok && Array.isArray(r.data) ? r.data : null;
    if (hasLog() && unitOn() !== unitSize()) await patchProfile({ unit_size: unitOn() });      // keep "today's unit" in step, as Stix does
  }
  async function addChange(next, date, before) {
    const ok = (v) => { const n = Math.round(Number(v) * 100) / 100; return isFinite(n) && n > 0 && n <= 100000 ? n : null; };
    const n = ok(next), b = hasLog() ? null : ok(before);
    A.msg = A.err = "";
    if (n == null || (!hasLog() && b == null)) A.err = "Unit size must be between $0.01 and $100,000.";
    else if (!/^\d{4}-\d{2}-\d{2}$/.test(date) || date > ymd() || date <= BASE_DATE) A.err = "Pick a start date that is today or earlier.";
    if (A.err) return changed();
    const rows = [...(b == null ? [] : [{ start_date: BASE_DATE, unit_size: b }]), { start_date: date, unit_size: n }];
    const r = await db("/rest/v1/unit_changes?on_conflict=user_id,start_date", { method: "POST", body: rows, prefer: "resolution=merge-duplicates,return=minimal" });
    if (!r.ok) A.err = `Couldn't save: ${r.error}`;
    else { await loadLog(); if (!A.err) A.msg = `Saved: $${n.toFixed(2)} per unit from ${nice(date)}.`; }
    changed();
  }
  async function removeChange(date) {
    A.msg = A.err = "";
    const left = A.log.filter((c) => c.start_date !== date && c.start_date !== BASE_DATE), base = A.log.find((c) => c.start_date === BASE_DATE);
    // Removing the last change also removes the "before" row, and the account goes back to that unit.
    const r = await db(`/rest/v1/unit_changes?${left.length ? `start_date=eq.${encodeURIComponent(date)}` : `user_id=eq.${encodeURIComponent(user().id)}`}`, { method: "DELETE" });
    if (!r.ok) A.err = `Couldn't remove it: ${r.error}`;
    else { if (!left.length && base) await patchProfile({ unit_size: Number(base.unit_size) }); await loadLog(); }
    changed();
  }
  async function deleteAccount() {
    A.busy = true; changed();
    const r = await db("/rest/v1/rpc/delete_my_account", { method: "POST", body: {} });
    A.busy = false;
    if (r.ok) { saveSession(null); A.confirmDelete = false; A.err = ""; A.msg = "Your account was deleted, with your picks in Dime and Stix."; }
    else A.err = `Couldn't delete the account: ${r.error}`;
    changed();
  }
  const ready = () => signedIn() && !!A.profile && !!A.profile.age_confirmed_at;

  // ---------- screens ----------
  const E = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const nice = (d) => new Date(`${d}T12:00:00`).toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" });
  const help = () => `Gambling problem? Call or text <a href="tel:${HELP.tel}">${HELP.name}</a> (1-800-697-3738), free and confidential. <a href="${HELP.url}" target="_blank" rel="noopener">More help</a>`;
  const note = () => `${A.err ? `<p class="small pk-err" role="alert">${E(A.err)}</p>` : ""}${A.msg ? `<p class="small ac-ok" role="status">${E(A.msg)}</p>` : ""}`;
  const card = (title, body) => `<div class="panel ac"><h3>${title}</h3><div class="body">${body}</div></div>`;
  // Sign in, 21+ step or loading; null once the account is ready.
  function gate(why = "") {
    if (!signedIn()) return card("Sign in", `${why ? `<p class="small"><b>${E(why)}</b></p>` : ""}
      <p class="small">Free. Save picks, lock them at tip and track your record. If you use Stix, it's the same account.</p>
      ${A.busy ? `<p class="muted small">Signing in…</p>` : `<div id="ac-gis" class="ac-gis"></div>
      <p id="ac-google-wrap" hidden><button type="button" class="ac-google" data-acredirect>Continue with Google</button></p>
      <p id="ac-alt-wrap" class="small muted" hidden>Google button not working? <button type="button" class="ac-link" data-acredirect>Try the other way</button></p>`}
      ${note()}<p class="small muted">Dime is for adults 21 and over. ${help()}</p><p class="small"><a href="privacy.html">What Dime stores</a></p>`);
    if (!A.profile) return card("Account", `${A.err ? `${note()}<button type="button" id="ac-retry">Try again</button> <button type="button" id="ac-out">Sign out</button>` : `<p class="muted small">Loading your account…</p>`}`);
    if (!A.profile.age_confirmed_at) return card("One more step", `<p class="small">Dime is a research tool for sports betting, for adults <b>21 and over</b>.</p>
      <form id="ac-age" class="ac-form"><label class="ac-check"><input type="checkbox" id="ac-age-in"> I am 21 or older.</label><button type="submit" id="ac-age-go" disabled>Continue</button></form>
      ${note()}<p class="small muted">${help()}</p><p class="small"><button type="button" id="ac-out">Sign out</button></p>`);
    return null;
  }
  function unitBox() {
    if (!A.log) return `<p class="small">Unit size: <b>$${unitSize().toFixed(2)}</b></p>`;
    const money = (id, label, v) => `<label class="small">${label} <input id="${id}" type="number" inputmode="decimal" min="0.01" step="0.01" value="${v}"></label>`;
    const rows = [...A.log].reverse().map((c) => `<div class="pk-row"><div class="small"><b>$${Number(c.unit_size).toFixed(2)}</b> ${c.start_date === BASE_DATE ? `<span class="muted">before your first change</span>` : `from ${nice(c.start_date)}`}</div>
      ${c.start_date === BASE_DATE ? "" : `<button type="button" class="pk-del" data-unitdel="${E(c.start_date)}" aria-label="Remove this unit change">✕</button>`}</div>`).join("");
    return `<form id="ac-unit" class="ac-form">${money("ac-unit-new", "New unit size ($)", "")}<label class="small">Starting on <input id="ac-unit-date" type="date" value="${ymd()}" max="${ymd()}"></label>
      ${hasLog() ? "" : money("ac-unit-before", "Unit size before that ($)", unitSize())}<button type="submit">Save change</button></form>
      <p class="small muted">Every pick is 1 unit. Picks made on or after the start date use the new size. This also changes your unit size in Stix.</p>${rows}`;
  }
  function view() {
    const g = gate(window.DIME_PICKS ? window.DIME_PICKS.why() : "");
    if (g) return g;
    const del = A.confirmDelete
      ? `<div class="ac-del"><p class="small"><b>Delete your account?</b> Dime and Stix share one account. This permanently removes your email and every pick <b>in both apps</b>. It can't be undone.</p>
          <button type="button" id="ac-del-yes" class="ac-danger" ${A.busy ? "disabled" : ""}>${A.busy ? "Deleting…" : "Yes, delete everything"}</button> <button type="button" id="ac-del-no">Cancel</button></div>`
      : `<button type="button" id="ac-del" class="ac-link ac-red">Delete my account</button>`;
    return card("Account", `<p class="small">Signed in as <b>${E(user().email)}</b></p><p><a class="betbtn" href="#/picks">My picks</a> ${window.DIME_ADMIN && window.DIME_ADMIN.isAdmin() ? `<a class="betbtn" href="#/admin">Admin</a> ` : ""}<button type="button" id="ac-out">Sign out</button></p>${note()}`) +
      card(`Unit size: $${unitOn().toFixed(2)}`, unitBox()) +
      card("Privacy and help", `<p class="small muted">${help()}</p><p class="small"><a href="privacy.html">What Dime stores</a></p>${del}`);
  }
  function bind() {
    const $ = (id) => document.getElementById(id), on = (id, ev, fn) => { const el = $(id); if (el) el.addEventListener(ev, fn); };
    mountGoogle();
    document.querySelectorAll("[data-acredirect]").forEach((b) => b.addEventListener("click", redirectSignIn));
    on("ac-retry", "click", () => { A.err = ""; changed(); loadProfile(); });
    on("ac-out", "click", signOut);
    on("ac-age-in", "change", (e) => { $("ac-age-go").disabled = !e.target.checked; });
    on("ac-age", "submit", async (e) => { e.preventDefault(); if ($("ac-age-in").checked) { await patchProfile({ age_confirmed_at: new Date().toISOString() }); changed(); } });
    on("ac-unit", "submit", (e) => { e.preventDefault(); addChange($("ac-unit-new").value, $("ac-unit-date").value, $("ac-unit-before") && $("ac-unit-before").value); });
    document.querySelectorAll("[data-unitdel]").forEach((b) => b.addEventListener("click", () => removeChange(b.dataset.unitdel)));
    on("ac-del", "click", () => { A.confirmDelete = true; A.err = A.msg = ""; changed(); });
    on("ac-del-no", "click", () => { A.confirmDelete = false; changed(); });
    on("ac-del-yes", "click", deleteAccount);
  }
  window.DIME_ACCOUNT = { signedIn, ready, user, unitOn, gate, view, bind, db, beacon, onChange: (f) => A.listeners.push(f), clearNotes: () => { A.msg = A.err = ""; } };
  if (signedIn()) loadProfile();
})();
