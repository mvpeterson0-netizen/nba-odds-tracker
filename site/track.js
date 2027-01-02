"use strict";
// Usage counts (ported from Stix's track.js; database: dime_log_events in supabase/001_dime_accounts.sql): which screens are opened,
// for how long while visible, and a fixed set of button taps, under a random id kept in this browser. Linked to the account once
// signed in. Never typed text or sign-in data. Live site only; opening the site with ?me=1 turns it off for that browser, ?me=0 on.
(function () {
  const ACC = window.DIME_ACCOUNT, h = location.hostname, qs = new URLSearchParams(location.search);
  const get = (k) => { try { return localStorage.getItem(k); } catch { return null; } };
  const set = (k, v) => { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch { /* ignore */ } };
  if (qs.get("me") === "1") set("dime_notrack", "1"); else if (qs.get("me") === "0") set("dime_notrack", null);
  const live = h.endsWith(".github.io") || h.endsWith(".sharpstix.com"), test = h === "localhost" && qs.get("supa");
  if (!ACC || (!live && !test) || get("dime_notrack") === "1" || !crypto.randomUUID) return;
  let device = get("dime_device");
  if (!/^[0-9a-f-]{36}$/.test(device || "")) { device = crypto.randomUUID(); set("dime_device", device); }
  const ua = navigator.userAgent, platform = /iPhone|iPod/.test(ua) ? "iphone" : /iPad/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1) ? "ipad" : /Android/.test(ua) ? "android" : "desktop";
  const standalone = matchMedia("(display-mode: standalone)").matches || !!navigator.standalone;

  let queue = [], cur = null;
  function push(k, n, d, s) {
    if (!/^[a-z_]{2,24}$/.test(n)) return;
    const e = { k, n, t: Date.now() }, dd = String(d ?? "").replace(/[^A-Za-z0-9 ._:|/=+-]/g, "").slice(0, 60);
    if (dd) e.d = dd;
    if (s != null) e.s = Math.round(s);
    queue.push(e);
    if (queue.length >= 20) flush();
  }
  function flush(closing) {
    while (queue.length) {
      const now = Date.now(), p_events = queue.splice(0, 50).map(({ t, ...e }) => ({ ...e, ago: Math.round((now - t) / 1000) }));
      ACC.beacon("/rest/v1/rpc/dime_log_events", { p_device: device, p_events, p_platform: platform, p_standalone: standalone }, closing);
    }
  }
  function openView() {
    if (/access_token|error/.test(location.hash) || document.visibilityState === "hidden") { cur = null; return; }
    let parts = location.hash.split("/").slice(1); const cbb = parts[0] === "cbb"; if (cbb) parts = parts.slice(1);
    const n = (parts[0] || "board").replace(/[^a-z]/g, "") || "board";
    cur = { n: (cbb ? "cbb_" : "") + n, d: ["player", "game", "team"].includes(n) ? parts[1] : "", at: Date.now() };
  }
  function closeView() { if (cur) push("view", cur.n, cur.d, (Date.now() - cur.at) / 1000); cur = null; }
  window.addEventListener("hashchange", () => { closeView(); openView(); });
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") { closeView(); flush(true); } else if (!cur) openView(); });
  window.addEventListener("pagehide", () => { closeView(); flush(true); });
  setInterval(() => flush(), 20000);

  const TAPS = [      // [selector, name, detail]
    ["[data-pick]", "pick", (b) => `${b.dataset.pick}|${b.dataset.mk}|${b.dataset.aid}`], ["[data-pkdel]", "pick_remove"], ["[data-pksig]", "signals_save"],
    ['a.betbtn[href*="fanduel.com"]', "bet_fd"], ['a.betbtn[href*="draftkings.com"]', "bet_dk"], ["[data-sig]", "signal_tile", (b) => b.dataset.sig],
    ["#tabs a[data-tab]", "tab", (b) => b.dataset.tab], ["#mode a", "mode", (b) => b.dataset.mode], ["[data-acredirect]", "signin_start"],
  ];
  document.addEventListener("click", (e) => {
    for (const [sel, n, d] of TAPS) { const b = e.target.closest && e.target.closest(sel); if (b) { push("tap", n, d && d(b)); return; } }
  }, true);

  let linked = null;
  function link() {
    const u = ACC.user(); if (!u) { linked = null; return; }
    if (linked === u.id) return;
    linked = u.id; flush();
    ACC.beacon("/rest/v1/rpc/dime_link_device", { p_device: device });
  }
  ACC.onChange(link); link(); openView();
})();
