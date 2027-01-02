"use strict";
// Dime front end (NBA props). Reads the JSON the GitHub Action writes to data/. No external libraries.

const FILES = ["run", "props", "updates", "research_theses", "signals"];
const CBB_FILES = ["cbb", "cbb_run", "cbb_teams", "cbb_scout"];   // college basketball (cbb.js); loaded the first time the CBB toggle is used
let MODE = "nba";                       // "nba" | "cbb": the section being shown (props.js and cbb.js read it)
const D = {};               // file name -> parsed JSON (or null if missing; undefined = not loaded yet)
let LIVE = null;            // recent workflow runs from the GitHub API (or null)
const app = document.getElementById("app");

// ---------- formatting ----------
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const NA = (t = "no data") => `<span class="na">${esc(t)}</span>`;
function fmtTime(iso, opts = {}) {
  if (!iso) return "";
  const d = new Date(iso);
  if (isNaN(d)) return esc(iso);
  return d.toLocaleString(undefined, { weekday: "short", month: "numeric", day: "numeric", hour: "numeric", minute: "2-digit", timeZoneName: "short", ...opts });
}
const fmtClock = (iso) => fmtTime(iso, { weekday: undefined, month: undefined, day: undefined });
function fmtDate(isoDate) {
  if (!isoDate) return "";
  const d = new Date(isoDate + "T12:00:00");
  return d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
}
function ago(iso) {
  const m = (Date.now() - new Date(iso).getTime()) / 60000;
  if (m < 1) return "just now";
  if (m < 60) return `${Math.round(m)} min ago`;
  if (m < 48 * 60) return `${(m / 60).toFixed(m < 600 ? 1 : 0)} h ago`;
  return `${Math.round(m / 1440)} days ago`;
}
const am = (v) => (v == null ? NA("—") : v > 0 ? `+${v}` : String(v));
const pt = (v, signed = true) => (v == null ? "" : signed && v > 0 ? `+${v}` : String(v));
const dec = (o) => (o > 0 ? 1 + o / 100 : 1 + 100 / -o);              // American -> decimal
const impl = (o) => (o == null ? null : o > 0 ? 100 / (o + 100) : -o / (-o + 100));
const median = (a) => { if (!a.length) return null; const s = [...a].sort((x, y) => x - y), m = s.length >> 1; return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2; };
const mode = (a) => { const c = new Map(); a.forEach((v) => c.set(v, (c.get(v) || 0) + 1)); let best = null, n = 0; c.forEach((k, v) => { if (k > n || (k === n && Math.abs(v) < Math.abs(best))) { best = v; n = k; } }); return best; };
const rows = (name) => (D[name] && D[name].rows) || [];

function thesisRegistryHtml() {
  const source = D.research_theses;
  if (!source) return `<div class="panel"><h3>Research Thesis Registry</h3><div class="body"><p class="muted small">Registry data is unavailable on this deploy.</p></div></div>`;
  const entries = source.entries || [];
  const statusLabel = (s) => ({
    proposed: "Proposed",
    needs_data: "Needs data",
    backtesting: "Backtesting",
    forward_monitoring: "Forward monitoring",
    validated: "Validated",
    rejected: "Rejected",
    retired: "Retired",
  }[s] || String(s || "Proposed").replace(/_/g, " "));
  const items = entries.map((t) => `<details>
    <summary><b>${esc(t.id)} · ${esc(t.title)}</b> <span class="muted small">— ${esc(statusLabel(t.status))}</span></summary>
    <p>${esc(t.question)}</p>
    ${t.scope ? `<p class="muted small"><b>Scope:</b> ${esc(t.scope)}</p>` : ""}
    ${t.data_needs ? `<p class="muted small"><b>Data needs:</b> ${esc(t.data_needs)}</p>` : ""}
    ${t.notes ? `<p class="muted small">${esc(t.notes)}</p>` : ""}
  </details>`).join("");
  return `<div class="panel"><h3>Research Thesis Registry (${entries.length})</h3><div class="body">
    <p class="muted small">Stable, versioned hypotheses for NBA prop research. Registering an idea does not change the production model or count as evidence. Discovery results and prospective validation must remain separate.</p>
    ${items || '<p class="muted">No NBA research theses have been registered yet.</p>'}
  </div></div>`;
}


// ---------- Log & sources ----------
function viewLog() {
  const run = D.run;
  const label = { ok: ["ok", "OK"], failed: ["out", "Failed"], no_key: ["dtd", "Waiting for API key"], skipped: ["other", "Skipped"], not_due: ["other", "Not due this run"] };
  let h = `<div class="grid2"><div class="panel"><h3>Last data pull</h3><div class="body">`;
  if (run) {
    h += `<div class="kv"><div>Finished</div><div>${fmtTime(run.finished_at)} (${ago(run.finished_at)})</div><div>Game date</div><div>${fmtDate(run.game_date)}</div>`;
    for (const [k, v] of Object.entries(run.sources || {})) {
      const [cls, txt] = label[v] || ["other", v];
      const f = D[k];
      h += `<div>${esc(k.replace(/_/g, " "))}</div><div><span class="st ${cls}">${esc(txt)}</span>${f && f.count != null ? ` <span class="muted small">${f.count} rows</span>` : ""}</div>`;
    }
    h += `</div>`;
  } else h += NA("Run summary not found.");
  if (run && run.props && run.props.credits) {
    h += `<div class="kv" style="margin-top:8px">` + Object.entries(run.props.credits).map(([k, v]) => `<div>PropLine requests left today</div><div>${v ?? "?"}</div>`).join("") + `</div>`;
  }
  h += `</div></div><div class="panel"><h3>Recent workflow runs</h3><div class="body">`;
  if (LIVE && LIVE.length) {
    h += `<table><thead><tr><th>Started</th><th>Trigger</th><th>Result</th></tr></thead><tbody>` +
      LIVE.slice(0, 10).map((r) => `<tr><td><a href="${esc(r.html_url)}">${fmtTime(r.run_started_at || r.created_at)}</a></td><td>${esc(r.event)}</td>
        <td><span class="st ${r.conclusion === "success" ? "ok" : r.conclusion ? "out" : "other"}">${esc(r.conclusion || r.status)}</span></td></tr>`).join("") + `</tbody></table>`;
  } else h += `<p class="muted">Couldn't reach the GitHub API (it limits anonymous requests). <a href="https://github.com/${esc(repo())}/actions">Open the runs on GitHub</a>.</p>`;
  h += `</div></div></div>
  ${propsLog()}
  <div class="panel"><h3>Sources</h3><div class="body">
    <table class="stable"><thead><tr><th>Data</th><th>Source</th><th>Notes</th></tr></thead><tbody>
      <tr><td data-label="Data">Schedule, scores, leaders</td><td data-label="Source">ESPN scoreboard feed</td><td class="note">Unofficial, undocumented endpoint; may change without notice.</td></tr>
      <tr><td data-label="Data">Player updates (notes icon)</td><td data-label="Source">ESPN injury + news feeds, ESPN box scores and rosters</td><td class="note">Unofficial, undocumented endpoints (no key, no SLA); may change or be blocked at any time. Disney's Terms of Use limit use to personal, noncommercial use and bar automated access. One extra request per run (league news).</td></tr>
      <tr><td data-label="Data">Rebound chances, potential assists</td><td data-label="Source"><a href="https://sportsdataverse.org">SportsDataverse</a> copy of NBA.com tracking</td><td class="note">CC BY 4.0. Refreshed once a morning and usually about a day behind. Potential assists come from the change in season totals; a game that can't be separated stays blank.</td></tr>
      <tr><td data-label="Data">Sportsbook odds</td><td data-label="Source"><a href="https://prop-line.com/docs">PropLine</a></td><td class="note">US books; moneyline, spread, total in American odds. Each pull is one request against the daily limit. No-vig % = each book's two moneyline prices normalized to 100%, averaged across books.</td></tr>
    </tbody></table>
    <p class="muted small">Lines are pulled at 7:00 AM Central for the NBA (and about 1 hour before each tip) and 8:00 AM Central for college, then refreshed every 30 minutes from 2 PM to 11 PM Central and hourly from 7 AM to 2 PM until tip; ESPN data refreshes on every run. Code and raw data: <a href="https://github.com/${esc(repo())}">github.com/${esc(repo())}</a></p>
  </div></div>`;
  return h;
}

function propsLog(px = D.props) {
  if (!px) return "";
  let h = `<div class="panel"><h3>Recent prop pulls</h3><div class="scroll"><table class="stable"><thead><tr><th>When</th><th>Game</th><th>Pull</th><th class="num">Min before tip</th><th>Status</th><th class="num">Prices</th><th class="num">Requests used / left today</th></tr></thead><tbody>`;
  const pulls = [...(px.pulls || [])].reverse().slice(0, 25);
  if (!pulls.length) h += `<tr><td colspan="7" class="muted">No prop pulls yet.</td></tr>`;
  for (const p of pulls) {
    const cls = p.status === "ok" ? "ok" : p.status === "empty" ? "other" : "out";
    h += `<tr><td data-label="When">${fmtTime(p.at)}</td><td data-label="Game">${esc(p.matchup)}</td><td data-label="Pull">${p.pull_type === "morning" ? (MODE === "cbb" ? "8 AM" : "7 AM") : "1 h pre-game"}</td><td class="num" data-label="Min before tip">${esc(p.minutes_before)}</td>
      <td data-label="Status"><span class="st ${cls}" title="${esc(p.note || "")}">${esc(p.status)}</span></td><td class="num" data-label="Prices">${esc(p.rows)}</td><td class="num" data-label="Requests">${esc(p.credits_last || "—")} / ${esc(p.credits_remaining || "—")}</td></tr>`;
  }
  h += `</tbody></table></div>`;
  const um = px.unmatched || {};
  if ((um.players || []).length || (um.games || []).length) {
    h += `<div class="body small muted">Names from the sportsbooks with no ESPN box score yet: ${esc((um.players || []).join(", ")) || "none"}.${(um.games || []).length ? ` Games not matched to ESPN: ${esc(um.games.join(", "))}.` : ""}</div>`;
  }
  return h + `</div>`;
}

// ---------- router ----------
// NBA:  #/board  #/results  #/signals  #/defense  #/picks  #/account  #/admin  #/log  #/guide  #/player/<id>[/<market>]
// CBB:  #/cbb/board (the Slate)  #/cbb/game/<id>  #/cbb/rundown  #/cbb/team/<abbr>  #/cbb/players  #/cbb/teams  #/cbb/results  #/cbb/account  #/cbb/log  #/cbb/guide  #/cbb/player/<id>
const SUB = { nba: "NBA props · 2026–27", cbb: "Power 4 college · 2026–27" };
const FOOT = {
  nba: `Games, results and player news: ESPN public data feeds (unofficial; can change without notice).
    Lines: <a href="https://prop-line.com">PropLine</a> (props: DraftKings, FanDuel), captured about 3 hours before tip — not closing lines.
    Rebound chances and potential assists: NBA.com tracking via <a href="https://sportsdataverse.org">SportsDataverse</a> (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>).
    Research tool only; not betting advice. <a href="privacy.html">Privacy</a>`,
  cbb: `Power 4 men's college basketball. Games, rankings and box scores: ESPN public data feeds (unofficial; can change without notice).
    Player points: <a href="https://prop-line.com">PropLine</a> (DraftKings, FanDuel), pulled at 8 AM Central. Spread and total: 8 AM Central and about 1 hour before tip. Both refresh until tip.
    Earlier games' shot attempts: <a href="https://sportsdataverse.org">SportsDataverse</a> (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>).
    Research tool only; not betting advice. <a href="privacy.html">Privacy</a>`,
};
const savedMode = () => { try { return localStorage.getItem("dime-mode") === "cbb" ? "cbb" : "nba"; } catch { return "nba"; } };
const hashFor = (m) => (m === "cbb" ? "#/cbb/board" : "#/board");

function setMode(m) {
  if (m !== MODE) { P.game = ""; P.q = ""; }          // game ids and searches don't carry across sections
  MODE = m;
  document.body.classList.toggle("cbb", m === "cbb");          // Saturday-stage look (stage.css)
  try { localStorage.setItem("dime-mode", m); } catch { /* private mode: just don't remember */ }
  document.querySelectorAll("#mode a").forEach((a) => { const on = a.dataset.mode === m; a.classList.toggle("on", on); a.setAttribute("aria-current", on ? "true" : "false"); });
  const sub = document.getElementById("brand-sub"); if (sub) sub.textContent = SUB[m];
  const foot = document.getElementById("foot"); if (foot) foot.innerHTML = FOOT[m];
}
function drawTabs(active) { window.DIME_TABS.draw(MODE, active); }      // tabbar.js

// One-time notice on the college side: the CBB model isn't validated yet. Shown the first time a
// user opens CBB; "Got it" (or ✕ / backdrop / Esc) remembers it in localStorage so it never shows again.
// Bump the key's version to show a reworded notice to everyone once more.
const CBB_NOTICE_KEY = "dime-cbb-notice-v1";
let cbbNoticeShown = false;                          // fallback when localStorage is blocked: once per page load
function showCbbNotice() {
  if (cbbNoticeShown || document.getElementById("cbb-notice")) return;
  try { if (localStorage.getItem(CBB_NOTICE_KEY)) return; } catch { /* private mode: fall back to once per load */ }
  cbbNoticeShown = true;
  const ov = document.createElement("div");
  ov.id = "cbb-notice"; ov.className = "share-ov";
  const ver = (D.cbb_teams && D.cbb_teams.model_version) ? "v" + esc(D.cbb_teams.model_version) : "—";
  ov.innerHTML = `<div class="share-box cbbn-box" role="alertdialog" aria-modal="true" aria-labelledby="cbbn-h" aria-describedby="cbbn-d">
    <div class="cbbn-band"><span class="cbbn-ico" aria-hidden="true">!</span><span>Model status notice</span></div>
    <div class="cbbn-body">
      <h3 id="cbbn-h">CBB Spread &amp; Total Model</h3>
      <dl class="cbbn-dl">
        <dt>Status</dt><dd><span class="cbbn-pill">Not validated</span></dd>
        <dt>Stage</dt><dd>Testing &amp; refinement</dd>
        <dt>Version</dt><dd>${ver}</dd>
      </dl>
      <p id="cbbn-d">This model has not been validated. It is still undergoing testing and refinements, and its projections, methods and results may change without notice. Projections are experimental and should not be relied on as predictions.</p>
      <p class="cbbn-fine">Dime is a research tool and does not provide betting advice.</p>
      <button class="cbbn-ok">I understand</button>
    </div></div>`;
  const close = () => {
    try { localStorage.setItem(CBB_NOTICE_KEY, new Date().toISOString()); } catch { /* not remembered across visits */ }
    ov.remove(); document.removeEventListener("keydown", onKey, true);
  };
  const onKey = (e) => { if (e.key === "Escape") close(); };
  ov.addEventListener("click", (e) => { if (e.target === ov || e.target.closest(".cbbn-ok")) close(); });
  document.addEventListener("keydown", onKey, true);
  document.body.appendChild(ov);
  ov.querySelector(".cbbn-ok").focus();
}

let cbbLoading = null;
function render() {
  let parts = (location.hash || hashFor(savedMode())).split("/");          // ["#", "cbb", "board", ...]
  const mode = parts[1] === "cbb" ? "cbb" : "nba";
  if (mode === "cbb") parts = ["#", ...parts.slice(2)];
  let [, tab, arg, sub] = parts;
  if (mode === "nba" && ["games", "odds", "standings", "injuries"].includes(tab)) { location.replace("#/board"); return; }   // removed pages
  const modeChanged = mode !== MODE;
  setMode(mode);
  const active = tab === "player" ? (mode === "cbb" ? "players" : "board") : tab === "game" ? "board" : tab === "team" ? "teams" : tab || "board";
  drawTabs(active);
  if (modeChanged) renderStatus();
  if (modeChanged && mode === "cbb" && D.cbb !== undefined) refresh();   // it isn't re-fetched while hidden: catch up now
  if (mode === "cbb" && D.cbb === undefined) {                // first visit: fetch the college files, then draw
    app.innerHTML = `<p class="muted pad">Loading college basketball…</p>`;
    cbbLoading = cbbLoading || loadFiles(CBB_FILES).then(() => { cbbLoading = null; renderStatus(); render(); });
    return;
  }
  if (mode === "cbb") showCbbNotice();                       // after the college files load, so the version is known
  const name = mode === "cbb" ? "cbb" : "props";
  if (NEEDS_HISTORY.includes(tab) && D[name] && D[name].history_v && !D[name].history_loaded) {
    if (HIST[name] && HIST[name].failed) {
      app.innerHTML = `<p class="pad">Older results didn't load. <button type="button" id="hist-retry">Try again</button> <a href="${R("board")}">Back to the board</a></p>`;
      document.getElementById("hist-retry").addEventListener("click", () => { HIST[name].failed = false; render(); });
    } else {
      app.innerHTML = `<p class="muted pad">Loading older results…</p>`;
      loadHistory(name).then(render);
    }
    return;
  }
  const account = () => (window.DIME_ACCOUNT ? window.DIME_ACCOUNT.view() : `<p class="pad">Accounts didn't load. Try refreshing.</p>`);
  const views = mode === "nba" ? { account, admin: () => (window.DIME_ADMIN ? window.DIME_ADMIN.view() : account()), picks: () => (window.DIME_PICKS ? window.DIME_PICKS.view() : account()), log: viewLog, signals: () => (window.DIME_SIGNALS ? window.DIME_SIGNALS.view(arg) : `<p class="pad">Signals didn't load. Try refreshing.</p>`) } : { account };
  const home = R("board");
  let propsView = false;
  try {
    let html = views[tab] ? views[tab]() : null;
    const section = mode === "cbb" ? window.DIME_CBB : window.STIX_PROPS;
    if (html == null && section) { html = section.render(tab, arg, sub); propsView = html != null; }
    if (mode === "nba" && tab === "results" && html != null) html += thesisRegistryHtml();
    app.innerHTML = html ?? `<p class="pad">Page not found. <a href="${home}">Back to the board</a>.</p>`;
  } catch (e) { console.error(e); app.innerHTML = `<p class="pad">This view hit an error: ${esc(e.message)}. The data may have changed shape — check the <a href="${R("log")}">Log</a>.</p>`; }
  if (["account", "picks", "admin"].includes(tab) && window.DIME_ACCOUNT) window.DIME_ACCOUNT.bind();
  if (propsView) { try { (mode === "cbb" ? window.DIME_CBB : window.STIX_PROPS).bind(tab, arg); } catch (e) { console.error(e); } }
}
// ---------- loading + status ----------
const repo = () => (D.run && D.run.repo) || "mvpeterson0-netizen/nba-odds-tracker";
const RUN = () => (MODE === "cbb" ? D.cbb_run : D.run);          // run summary of the section being shown
// Older results (lines before yesterday) are a separate file per section, fetched the first time a screen needs them:
// Results, Defense and player pages. Once opened they stay loaded, and are re-fetched only when their version changes.
const HIST = {};                        // "props" | "cbb" -> { data, loading, failed }
const NEEDS_HISTORY = ["results", "defense", "player", "picks"];
function mergeHistory(name) {
  const core = D[name], h = HIST[name] && HIST[name].data;
  if (!core || !h || h.v !== core.history_v || core.history_loaded) return;
  for (const [aid, games] of Object.entries(h.lines || {})) core.lines[aid] = { ...games, ...core.lines[aid] };
  for (const [aid, log] of Object.entries(h.logs || {})) if (!core.logs[aid]) core.logs[aid] = log;
  if (h.defense) core.defense = h.defense;
  core.history_loaded = true;
}
function loadHistory(name) {
  const s = HIST[name] = HIST[name] || {}, v = D[name].history_v;
  if (s.data && s.data.v === v) { mergeHistory(name); return Promise.resolve(); }
  s.loading = s.loading || (async () => {
    try {
      const r = await fetch(`data/${name}_history.json?v=${v}`);
      if (!r.ok) throw new Error(r.status);
      s.data = { ...(await r.json()), v };
      s.failed = false;
    } catch { s.failed = true; }
    s.loading = null;
    mergeHistory(name);
  })();
  return s.loading;
}
async function loadFiles(list) {
  await Promise.all(list.map(async (f) => {
    try {
      const r = await fetch(`data/${f}.json?t=${Date.now()}`, { cache: "no-store" });
      D[f] = r.ok ? await r.json() : null;
    } catch { D[f] = null; }
  }));
  // Older results already opened once: attach them to the fresh file before anything redraws.
  await Promise.all(Object.keys(HIST).filter((n) => list.includes(n) && D[n] && D[n].history_v).map(loadHistory));
}
// The college file is the bigger one, so it is only re-fetched while the college section is open.
const loadAll = () => loadFiles(MODE === "cbb" ? [...FILES, ...CBB_FILES] : FILES);
async function liveRuns() {
  try {
    const r = await fetch(`https://api.github.com/repos/${repo()}/actions/workflows/update-data.yml/runs?per_page=20`);
    if (!r.ok) return null;
    return (await r.json()).workflow_runs || null;
  } catch { return null; }
}
// Status line and warning banner for the section being shown (uses the last workflow-run list, fetched once by status()).
function renderStatus() {
  const st = document.getElementById("status"), stale = document.getElementById("stale");
  const warn = [];
  const run = RUN(), t = run && run.finished_at;
  if (t) {
    st.innerHTML = `Updated ${ago(t)}<span class="full"> (${fmtTime(t)})</span>`;   // phones show just "Updated 4 min ago"
    if (Date.now() - new Date(t).getTime() > 75 * 60000) warn.push(`Data may be stale: the last pull was ${ago(t)}.`);
    const failed = Object.entries(run.sources || {}).filter(([, v]) => v === "failed").map(([k]) => k.replace(/_/g, " "));
    if (failed.length) warn.push(`Last pull failed for: ${failed.join(", ")}. Showing the previous data for those.`);
  } else st.textContent = MODE === "cbb" ? "No college run yet" : "No run summary";
  const latest = LIVE && LIVE.find((r) => r.status === "completed");
  if (latest && latest.conclusion !== "success") warn.push(`The most recent workflow run (${fmtTime(latest.updated_at)}) ended with "${latest.conclusion}".`);
  stale.hidden = !warn.length; stale.textContent = warn.length ? "⚠ " + warn.join(" ") : "";
  st.classList.toggle("bad", warn.length > 0);
}
async function status() {
  renderStatus();
  LIVE = await liveRuns();
  renderStatus();
  if (/^#\/(cbb\/)?log/.test(location.hash || "")) render();
}
// Pick up new data without a manual reload: every 5 minutes, when the tab comes back into view, and on switching sections.
async function refresh() {
  const before = RUN() && RUN().finished_at;
  await loadAll();
  if ((RUN() && RUN().finished_at) !== before) {
    const typing = document.activeElement && document.activeElement.tagName === "INPUT";
    if (!typing) render();
    status();
  }
}

(async function init() {
  await loadAll();
  const wantsCbb = (location.hash || hashFor(savedMode())).startsWith("#/cbb");
  if (!wantsCbb && !D.run && !D.props) {
    app.innerHTML = `<p class="pad">Could not load data yet. The first scheduled run may still be in progress.</p>`;
    document.getElementById("status").textContent = "No data";
    return;
  }
  window.addEventListener("hashchange", () => { render(); window.scrollTo(0, 0); });
  render();
  if (window.DIME_PICKS) window.DIME_PICKS.ready();
  status();
  setInterval(refresh, 5 * 60 * 1000);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") refresh(); });
})();

// Installable app: register the service worker (network-first; offline fallback only).
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => { navigator.serviceWorker.register("sw.js").catch(() => {}); });
}
