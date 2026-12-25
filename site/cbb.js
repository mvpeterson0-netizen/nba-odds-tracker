"use strict";
// Dime college basketball: Power 4 games, player points only. Loaded after props.js (which it borrows from: the player
// page, chart, form/hit helpers, date tabs, headshots) and before app.js. Data: data/cbb.json (cbb_tracker/build.py),
// same shape as props.json but with a single market, so props.js works on it unchanged once MODE is "cbb".
(function () {
  const MK = "player_points";
  const confChips = (gid) => {
    const g = gameOf(gid);
    return [...new Set([g.ac, g.hc].filter(Boolean))].map((c) => `<span class="chip">${esc(c)}</span>`).join(" ");
  };
  const gameStatus = (gid) => {
    const g = gameOf(gid);
    if (g.final) return `Final ${g.as ?? ""}–${g.hs ?? ""}`;
    if (g.state === "in") return `<span class="live">● ${esc(g.status || "Live")}</span> ${g.as ?? ""}–${g.hs ?? ""}`;
    return esc(fmtClock(g.start));
  };
  // Game spread and total (bulk pull at 8 AM and about 1 hour before tip): "DUKE -7.5 · O/U 151.5 ▼1.5".
  const sgn = (x) => (x > 0 ? "+" : "") + n1(x);
  // Model (Barttorvik ratings; docs/CBB_TEAM_MODEL.md): model spread and total, and how far each is from the market.
  function modelHtml(gid) {
    const d = D.cbb_teams;
    if (!d) return "";
    if (!d._byGid) d._byGid = Object.fromEntries((d.matchups || []).map((m) => [m.gid, m]));
    const m = d._byGid[gid];
    if (!m || !m.proj || m.final) return "";      // not for finished games: the ratings are today's, so a model line there would look like hindsight
    const lean = (gap, hi, lo) => (gap == null ? "" : Math.abs(gap) < 0.05 ? "even" : `${esc(gap > 0 ? hi : lo)} ${n1(Math.abs(gap))}`);
    const ls = lean(m.gap_sp, m.home, m.away), lt = lean(m.gap_tot, "Over", "Under");
    const tip = `Model v${d.model_version || "?"}: Barttorvik adjusted offense, defense and tempo, with the margin stretched by ${d.params ? d.params.stretch : 1.2} and ${m.neu ? "no home-court swing (neutral site)" : `a ${d.params ? d.params.hca : 3.5}-point home-court swing`}. The lean is model minus market, not a pick. See the scorecard on the Teams tab.`;
    return `<span class="gline gmodel" title="${esc(tip)}">Model <b>${esc(m.home)} ${sgn(-m.proj.margin)}</b> · O/U <b>${n1(m.proj.total)}</b>${ls || lt ? ` <span class="lean">lean ${[ls, lt].filter(Boolean).join(" · ")}</span>` : ""}</span>`;
  }
  function glineHtml(gid) {
    const mh = modelHtml(gid);
    const gl = (PX().game_lines || {})[gid], g = gameOf(gid);
    if (!gl || (gl.sp == null && gl.tot == null)) return mh;
    const mv = (cur, old) => (cur != null && old != null && cur !== old ? ` <span class="mv ${cur > old ? "up" : "down"}">${cur > old ? "▲" : "▼"}${n1(Math.abs(cur - old))}</span>` : "");
    const am = gl.am || {};
    const parts = [];
    if (gl.sp != null) parts.push(`<b>${esc(g.home || "")} ${sgn(gl.sp)}</b>${mv(gl.sp, am.sp)}`);
    if (gl.tot != null) parts.push(`O/U <b>${n1(gl.tot)}</b>${mv(gl.tot, am.tot)}`);
    const tip = `${bookShort(gl.book)}${gl.cap ? `, captured ${fmtTime(gl.cap)} (${gl.mb} min before tip)` : ""}` +
      (gl.am ? `. 8 AM: ${gl.am.sp != null ? esc(g.home || "") + " " + sgn(gl.am.sp) : ""}${gl.am.tot != null ? " / O/U " + n1(gl.am.tot) : ""}` : "");
    return `<span class="gline" title="${esc(tip)}">${parts.join(" · ")}</span>${mh}`;
  }
  const byStart = (a, b) => String(gameOf(a).start).localeCompare(String(gameOf(b).start));
  const phone = () => !!(window.matchMedia && window.matchMedia("(max-width: 760px)").matches);
  const plink = (aid) => R(`player/${encodeURIComponent(aid)}`);

  // ---------- Board ----------
  function viewBoard() {
    if (!PX()) return `<p class="muted pad">College basketball data isn't available yet. It's built on each scheduled run — check the <a href="#/cbb/log">Log</a>.</p>`;
    const date = dayET(P.day);
    const all = propRows(date);
    const withLines = new Set(all.map((r) => r.gid));
    const gids = [...new Set([...withLines, ...gamesOn(date)])].sort(byStart);
    const lined = gids.filter((g) => withLines.has(g)), bare = gids.filter((g) => !withLines.has(g));
    if (P.game && !lined.includes(P.game)) P.game = "";
    const q = P.q.trim().toLowerCase();
    const pl = (aid) => PX().players[aid] || { name: aid };
    const rows = all.filter((r) => (!P.game || r.gid === P.game) && (!q || pl(r.aid).name.toLowerCase().includes(q)));

    let h = `<div class="dayseg">${DAYS.map(([o, l]) => `<button data-pday="${o}" class="${P.day === o ? "on" : ""}">${l}<span>${fmtDate(dayET(o))}</span></button>`).join("")}</div>`;
    if (lined.length) h += `<div class="gamebar">` + lined.map((g) => `<button class="gchip ${P.game === g ? "on" : ""}" data-pgid="${esc(g)}"><b>${esc(gLabel(g))}</b><span class="muted small">${gameOf(g).final ? "Final" : esc(fmtClock(gameOf(g).start))}</span></button>`).join("") + `</div>`;
    h += `<div class="filters fsearch"><input type="search" id="p-q" placeholder="Search player" aria-label="Search player" value="${esc(P.q)}"></div>`;
    if (!gids.length) return h + `<p class="muted">No Power 4 games ${P.day < 0 ? "were played" : "scheduled"} on ${fmtDate(date)}.</p>`;
    if (lined.length && !rows.length) h += `<p class="muted">No players match that search.</p>`;

    const byGame = new Map();
    for (const r of rows) {
      if (!byGame.has(r.gid)) byGame.set(r.gid, []);
      byGame.get(r.gid).push(r);
    }
    const isPhone = phone();
    for (const gid of lined.filter((g) => byGame.has(g))) {
      const plist = byGame.get(gid).sort((a, b) => b.l.line - a.l.line);
      const g = gameOf(gid);
      h += `<section class="mgame"><div class="mgame-h">${gameHeader(gid)} ${confChips(gid)} ${glineHtml(gid)}</div>`;
      if (isPhone) {
        // One row per player: line (big) with season avg, or the actual once graded; last-5 average; hit rate.
        const teams = [g.away, g.home].filter(Boolean);
        const order = [...teams, ...new Set(plist.map((r) => pl(r.aid).team || "").filter((t) => !teams.includes(t)))];
        h += `<table class="bgrid cbbgrid"><thead><tr><th>Player</th><th>PTS</th><th>L5</th><th>HIT</th></tr></thead><tbody>`;
        for (const tm of order) {
          const tp = plist.filter((r) => (pl(r.aid).team || "") === tm);
          if (!tp.length) continue;
          const conf = tm === g.away ? g.ac : tm === g.home ? g.hc : null;
          h += `<tr class="rteam"><td colspan="4">${teamDot(tm)}${esc(tm)}${conf ? ` · ${esc(conf)}` : ""}</td></tr>`;
          for (const { aid, l } of tp) {
            const p = pl(aid), href = `${plink(aid)}/${MK}`, tip = esc(lineTip(l));
            const f = form(aid, MK, date, l.line);
            let cell;
            if (l.res === "void") cell = `<td class="bc void" title="${tip}"><a href="${href}"><b>${n1(l.line)}</b><small>DNP</small></a></td>`;
            else if (l.res && l.res !== "pending") cell = `<td class="bc ${l.res}" title="${tip}"><a href="${href}"><b>${n1(l.line)}</b><small>act ${n1(l.act)}</small></a></td>`;
            else {
              const cls = f.avg == null ? "" : f.avg > l.line ? "above" : f.avg < l.line ? "below" : "";
              cell = `<td class="bc ${cls}${l.pt === "morning" ? " am" : ""}" title="${tip}"><a href="${href}"><b>${n1(l.line)}</b><small>${f.avg == null ? "no games" : "avg " + n1(f.avg)}</small></a></td>`;
            }
            h += `<tr><td class="bname"><a href="${plink(aid)}">${face(aid, p.name)}<span class="nm">${esc(p.name)}</span></a></td>${cell}
              <td class="bc plain"><b>${n1(f.l5)}</b></td><td class="bc plain">${hitHtml(f)}</td></tr>`;
          }
        }
        h += `</tbody></table>`;
      } else {
        h += `<div class="panel scroll"><table class="ptable"><thead><tr><th>Player</th><th class="num">Line</th><th class="num">Over/Under</th><th>Book</th>
          <th class="num" title="Average over tracked games played">AVG</th><th class="num" title="Last 5 games played">L5</th><th class="num" title="Over this line, last ${HIT_N} games played">HIT</th><th>Trend</th><th class="num">Actual</th><th>Result</th></tr></thead><tbody>`;
        for (const { aid, l } of plist) {
          const p = pl(aid), f = form(aid, MK, date, l.line);
          h += `<tr class="plr"><td class="pcell"><a class="pc-a" href="${plink(aid)}">${face(aid, p.name)}<b>${esc(p.name)}</b></a><div class="muted small">${teamDot(p.team)}${esc(p.team || "")}${p.pos ? " · " + esc(p.pos) : ""}${p.nolog ? " · no games yet" : ""}</div></td>
            <td class="num" title="${esc(lineTip(l))}"><a class="lnk" href="${plink(aid)}/${MK}">${lineCell(l)}</a></td><td class="num">${lineOdds(l)}</td><td class="muted">${bookShort(l.book)}</td>
            <td class="num">${n1(f.avg)}</td><td class="num">${n1(f.l5)}</td><td class="num">${hitHtml(f)}</td><td>${trendHtml(f)}</td>
            <td class="num">${l.act != null ? `<b>${n1(l.act)}</b>` : ""}</td><td>${resHtml(l)}</td></tr>`;
        }
        h += `</tbody></table></div>`;
      }
      h += `</section>`;
    }
    // Power 4 games with no points line: most of a day's games, since books only post props for some.
    if (bare.length && !P.game && !q) {
      const why = P.day < 0 ? "No player-points lines were captured for these games."
        : "Books post props for only some games. Dime checks at 8:00 AM Central on game day (and about hourly until props post); a game moves up to the board once a points line posts. Spread and total, when posted, show beside each game.";
      h += `<section class="mgame"><div class="mgame-h"><b>No points lines</b> <span class="muted small">${bare.length} game${bare.length === 1 ? "" : "s"}</span></div>
        <p class="muted small">${why}</p><ul class="nolines">${bare.map((g) => `<li><b>${esc(gLabel(g))}</b> ${confChips(g)} <span class="muted small">${gameStatus(g)}</span> ${glineHtml(g)}</li>`).join("")}</ul></section>`;
    }
    return h;
  }

  // ---------- Results ----------
  function viewResults() {
    if (!PX()) return `<p class="muted pad">No college data yet.</p>`;
    const shown = (r) => r.l.res === "over" || r.l.res === "under";   // like the NBA Results: voids and pushes hidden
    const dates = lineDates().filter((d) => propRows(d).some(shown)).reverse();
    if (!dates.length) return `<p class="muted">No graded props yet. Props are graded once each game is final and its box score is in.</p>`;
    const tally = (rs) => { const t = { over: 0, under: 0 }; rs.forEach((r) => { if (t[r.l.res] != null) t[r.l.res]++; }); return t; };
    let h = `<p class="callout">Green = over, red = under. Power 4 player points.</p>`;
    dates.forEach((d, di) => {
      const rs = propRows(d).filter(shown), t = tally(rs);
      h += `<details class="panel resday" ${di === 0 ? "open" : ""}><summary><b>${fmtDate(d)}</b> <span class="muted small"><span class="res over">${t.over} over</span> · <span class="res under">${t.under} under</span></span></summary>`;
      const gids = [...new Set(rs.map((r) => r.gid))].sort(byStart);
      for (const gid of gids) {
        const g = gameOf(gid), grs = rs.filter((x) => x.gid === gid);
        const team = (aid) => (PX().players[aid] || {}).team || "";
        h += `<div class="rgame"><div class="rgame-h"><b>${esc(g.away || "")} ${g.as ?? ""}</b> @ <b>${esc(g.home || "")} ${g.hs ?? ""}</b>${g.final ? ` <span class="muted small">Final</span>` : ""} ${confChips(gid)}</div>
          <table class="rgrid"><thead><tr><th>Player</th><th>Line</th><th>Act</th><th>Diff</th></tr></thead><tbody>`;
        const teams = [g.away, g.home];
        const groups = [...teams.map((tm) => [tm, grs.filter((r) => team(r.aid) === tm)]), ["", grs.filter((r) => !teams.includes(team(r.aid)))]];
        for (const [tm, list] of groups) {
          if (!list.length) continue;
          if (tm) h += `<tr class="rteam"><td colspan="4">${teamDot(tm)}${esc(tm)}</td></tr>`;
          for (const { aid, l } of list.sort((a, b) => b.l.line - a.l.line)) {
            const nm = (PX().players[aid] || {}).name || aid, diff = l.act - l.line;
            const tip = `Line ${n1(l.line)}, actual ${n1(l.act)}: ${l.res}`;
            h += `<tr><td class="rname"><a href="${plink(aid)}">${face(aid, nm)}<span class="nm">${esc(nm)}</span></a></td>
              <td class="rc ${l.res}" title="${tip}"><b>${n1(l.line)}</b></td><td class="rc ${l.res}" title="${tip}"><b>${n1(l.act)}</b></td>
              <td class="rc ${l.res}" title="${tip}"><b>${diff > 0 ? "+" : ""}${n1(diff)}</b></td></tr>`;
          }
        }
        h += `</tbody></table></div>`;
      }
      h += `</details>`;
    });
    const t = tally(dates.flatMap((d) => propRows(d)).filter(shown)), n = t.over + t.under;
    h += `<div class="panel"><h3>Season so far</h3><div class="scroll"><table><thead><tr><th>Market</th><th class="num">Over</th><th class="num">Under</th><th class="num">Over %</th></tr></thead><tbody>
      <tr><td>Points</td><td class="num">${t.over}</td><td class="num">${t.under}</td><td class="num">${n ? Math.round((t.over / n) * 100) + "%" : "—"}</td></tr></tbody></table></div></div>`;
    return h;
  }


  // ---------- Teams: pace, efficiency and four factors, plus market vs model (data/cbb_teams.json, cbb_tracker/team_metrics.py) ----------
  const T = { span: "season", sort: "net", dir: -1, conf: "" };
  const TD = () => D.cbb_teams;
  const SPANS = [["season", "Season"], ["l10", "Last 10"], ["l5", "Last 5"]];
  const num = (v, d = 1) => (v == null ? "—" : Number(v).toFixed(d));
  const recStr = (a) => (a ? `${a[0]}-${a[1]}${a[2] ? "-" + a[2] : ""}` : "—");
  // key, label, hover text, value getter (team, selected-span summary), lower-is-better (sorts ascending first)
  const TCOLS = [
    ["pace", "Pace", "Possessions per 40 minutes, from our box scores (Power 4 games only)", (t, s) => s && s.pace, 0],
    ["ortg", "ORtg", "Points per 100 possessions scored", (t, s) => s && s.ortg, 0],
    ["drtg", "DRtg", "Points per 100 possessions allowed (lower is better)", (t, s) => s && s.drtg, 1],
    ["net", "Net", "ORtg minus DRtg", (t, s) => s && s.net, 0],
    ["efg", "eFG%", "Effective field goal %: (FGM + 0.5 x 3PM) / FGA", (t, s) => s && s.efg, 0],
    ["tov", "TO%", "Turnovers per 100 plays (lower is better)", (t, s) => s && s.tov, 1],
    ["orb", "OR%", "Share of available offensive rebounds taken", (t, s) => s && s.orb, 0],
    ["ftr", "FTr", "Free throw attempts per field goal attempt", (t, s) => s && s.ftr, 0],
    ["tpar", "3PAr", "Share of field goal attempts that are threes", (t, s) => s && s.tpar, 0],
    ["d_efg", "deFG%", "Opponents' eFG% (lower is better)", (t, s) => s && s.d_efg, 1],
    ["d_tov", "dTO%", "Opponents' turnovers per 100 plays (higher is better)", (t, s) => s && s.d_tov, 0],
    ["drb", "DR%", "Share of available defensive rebounds taken", (t, s) => s && s.drb, 0],
    ["d_ftr", "dFTr", "Opponents' free throw attempts per field goal attempt (lower is better)", (t, s) => s && s.d_ftr, 1],
    ["adjo", "AdjO", "Barttorvik adjusted offense: points per 100 possessions vs an average opponent", (t) => t.tv && t.tv.adjoe, 0],
    ["adjd", "AdjD", "Barttorvik adjusted defense (lower is better)", (t) => t.tv && t.tv.adjde, 1],
    ["adjt", "AdjT", "Barttorvik adjusted tempo: possessions per 40 minutes", (t) => t.tv && t.tv.adjt, 0],
    ["trank", "T-Rank", "Barttorvik overall rank", (t) => t.tv && t.tv.rank, 1],
    ["ats", "ATS", "Against the spread in tracked games with a captured line: covered-failed-push", (t) => (t.ats ? t.ats[0] - t.ats[1] : null), 0],
    ["ou", "O/U", "Over-under-push in tracked games with a captured line", (t) => (t.ou ? t.ou[0] - t.ou[1] : null), 0],
  ];
  const leanTxt = (gap, hi, lo) => (gap == null ? "—" : Math.abs(gap) < 0.05 ? "even" : `<span class="lean ${gap > 0 ? "hi" : "lo"}">${esc(gap > 0 ? hi : lo)} ${n1(Math.abs(gap))}</span>`);
  const mvTag = (cur, old) => (cur != null && old != null && cur !== old ? ` <span class="mv ${cur > old ? "up" : "down"}">${cur > old ? "▲" : "▼"}${n1(Math.abs(cur - old))}</span>` : "");

  function matchRow(m) {
    const pr = m.proj;
    const when = m.state === "in" ? `<span class="live">● ${esc(m.status || "Live")}</span>` : `${esc(fmtDate(m.date))} ${esc(fmtClock(m.start))}`;
    return `<tr><td data-label="Game">${teamDot(m.away)}<b>${esc(m.away)}</b> ${m.neu ? "vs" : "@"} ${teamDot(m.home)}<b>${esc(m.home)}</b>${m.neu ? ` <span class="chip" title="Neutral site">N</span>` : ""}</td><td data-label="Tip" class="small">${when}</td>
      <td class="num" data-label="Market spread">${m.sp != null ? `${esc(m.home)} ${sgn(m.sp)}${mvTag(m.sp, m.am_sp)}` : "—"}</td>
      <td class="num" data-label="Model spread">${pr ? `${esc(m.home)} ${sgn(-pr.margin)}` : "—"}</td>
      <td class="num" data-label="Spread lean">${leanTxt(m.gap_sp, m.home, m.away)}</td>
      <td class="num" data-label="Market total">${m.tot != null ? n1(m.tot) + mvTag(m.tot, m.am_tot) : "—"}</td>
      <td class="num" data-label="Model total">${pr ? n1(pr.total) : "—"}</td>
      <td class="num" data-label="Total lean">${leanTxt(m.gap_tot, "Over", "Under")}</td>
      <td class="num" data-label="Model pace">${pr ? n1(pr.poss) : "—"}</td></tr>`;
  }


  // Model scorecard: projections frozen before tip (data/cbb/projections.csv), scored against final results, one row per model version.
  const recCell = (r) => (!r || r.w + r.l + r.p === 0 ? "—" : `<span title="95% interval for the win rate: ${r.ci ? r.ci[0] + "% to " + r.ci[1] + "%" : "n/a"}">${r.w}-${r.l}${r.p ? "-" + r.p : ""}${r.pct != null ? ` <span class="muted small">${r.pct}%</span>` : ""}</span>`);
  const errCell = (a, b) => (a == null ? "—" : `${n1(a)} <span class="muted small">/ ${n1(b)}</span>`);
  function scorecardHtml(d) {
    const sc = d.scorecards || {}, vers = Object.keys(sc).sort((a, b) => b.localeCompare(a, undefined, { numeric: true }));
    let h = `<div class="panel"><h3>Model scorecard</h3>`;
    if (!vers.length) return h + `<div class="body muted">No projections logged yet. Each game's projection is frozen at the 8 AM and 1-hour-before-tip captures and scored once the game finishes. The first ones are written on the next run that has Barttorvik ratings saved.</div></div>`;
    h += `<div class="scroll"><table class="ptable"><thead><tr><th>Version</th><th class="num">Scored</th><th class="num">Waiting</th>
      <th class="num" title="Average miss of the final margin, in points: model / market. Lower is better.">Spread error<br><span class="small muted">model / market</span></th>
      <th class="num" title="Average miss of the final total, in points: model / market. Lower is better.">Total error<br><span class="small muted">model / market</span></th>
      <th class="num">Spread lean<br><span class="small muted">any</span></th><th class="num">≥ 2 pts</th><th class="num">≥ 4 pts</th>
      <th class="num">Total lean<br><span class="small muted">any</span></th><th class="num">≥ 3 pts</th><th class="num">≥ 6 pts</th></tr></thead><tbody>`;
    for (const v of vers) {
      const x = sc[v], sl = x.spread_leans || {}, tl = x.total_leans || {};
      h += `<tr><td><b>v${esc(v)}</b>${v === d.model_version ? ` <span class="chip">shown</span>` : ""}</td><td class="num">${x.scored}</td><td class="num">${x.pending}</td>
        <td class="num">${errCell(x.spread.mae_model, x.spread.mae_market)}</td><td class="num">${errCell(x.total.mae_model, x.total.mae_market)}</td>
        <td class="num">${recCell(sl["0.0"])}</td><td class="num">${recCell(sl["2.0"])}</td><td class="num">${recCell(sl["4.0"])}</td>
        <td class="num">${recCell(tl["0.0"])}</td><td class="num">${recCell(tl["3.0"])}</td><td class="num">${recCell(tl["6.0"])}</td></tr>`;
    }
    return h + `</tbody></table></div><div class="body small muted">Leans are the side or total the model liked more than the market, scored win-loss-push (the % leaves out pushes; hover for its 95% interval). Break-even at -110 is 52.4%. For the model to be useful as a predictor its error should be below the market's; for a lean to be worth acting on, the interval has to sit clear of 52.4%, which takes many more games than we have early on.
      Each version is frozen once it has logged projections and keeps being scored when a newer one ships. A projection counts only if it was written before tip; the pregame line is used, else the 8 AM line. Rules: <code>docs/CBB_TEAM_MODEL.md</code>.</div></div>`;
  }

  function viewTeams() {
    const d = TD();
    if (!d) return `<p class="muted pad">Team stats aren't available yet. They are built on each scheduled run — check the <a href="#/cbb/log">Log</a>.</p>`;
    const tv = d.torvik || {};
    const upcoming = (d.matchups || []).filter((m) => !m.final && (m.sp != null || m.tot != null));
    const done = (d.matchups || []).filter((m) => m.final).slice(-12).reverse();
    let h = `<div class="panel"><h3>Market vs model: upcoming games with a line</h3><div class="scroll">`;
    if (upcoming.length) {
      h += `<table class="ptable tmatch"><thead><tr><th>Game</th><th>Tip</th><th class="num" title="Latest DraftKings/FanDuel capture; arrow shows the move since 8 AM">Market spread</th><th class="num" title="Barttorvik adjusted ratings and tempo, plus a home-court swing (none at a neutral site)">Model spread</th>
        <th class="num" title="Which side the model likes more than the market, and by how many points">Lean</th><th class="num">Market total</th><th class="num">Model total</th><th class="num">Lean</th><th class="num" title="Home tempo x away tempo / league average tempo">Model pace</th></tr></thead><tbody>${upcoming.map(matchRow).join("")}</tbody></table>`;
    } else h += `<div class="body muted">No upcoming Power 4 games with a captured spread or total right now.</div>`;
    h += `</div><div class="body small muted">Model v${esc(d.model_version || "?")}: Barttorvik's adjusted offense, defense and tempo. The margin is stretched by ${d.params ? d.params.stretch : 1.2}, because v1.0 made mismatches too close, and the home team gets ${d.params ? d.params.hca : 3.5} points, except at a neutral site (N). The lean is a difference from the market, not a pick. Projections are frozen before tip and scored in the scorecard below.
      ${tv.asof ? `Ratings from ${esc(fmtDate(tv.asof))}.` : `<b>No Barttorvik ratings saved yet</b>, so there are no model numbers.`}</div></div>`;

    h += scorecardHtml(d);
    const confs = ["", ...new Set((d.teams || []).map((t) => t.conf).filter(Boolean)), "Other"];
    const teams = (d.teams || []).filter((t) => !T.conf || (T.conf === "Other" ? !t.conf : t.conf === T.conf));
    const col = TCOLS.find((c) => c[0] === T.sort);
    const val = (t) => { const v = col ? col[3](t, t[T.span]) : null; return v == null ? null : v; };
    const rows = teams.map((t) => ({ t, v: val(t) })).sort((a, b) => T.sort === "name" ? String(a.t.name).localeCompare(String(b.t.name)) * T.dir : (a.v == null) - (b.v == null) || (a.v == null ? 0 : (a.v - b.v) * T.dir) || String(a.t.name).localeCompare(String(b.t.name)));
    h += `<div class="panel"><h3>Team metrics</h3><div class="body"><div class="dayseg tspans">${SPANS.map(([k, l]) => `<button data-tspan="${k}" class="${T.span === k ? "on" : ""}">${l}</button>`).join("")}</div>
      <div class="gamebar">${confs.map((c) => `<button class="gchip ${T.conf === c ? "on" : ""}" data-tconf="${esc(c)}"><b>${esc(c || "All")}</b></button>`).join("")}</div></div>
      <div class="scroll"><table class="ptable ttable"><thead><tr><th class="sortable" data-tsort="name">Team</th><th class="num">G</th>${TCOLS.map((c) => `<th class="num sortable ${T.sort === c[0] ? "sorted" : ""}" data-tsort="${c[0]}" title="${esc(c[2])}">${c[1]}${T.sort === c[0] ? (T.dir < 0 ? " ▼" : " ▲") : ""}</th>`).join("")}</tr></thead><tbody>`;
    for (const { t } of rows) {
      const s = t[T.span];
      const cell = (c) => {
        const v = c[3](t, s);
        if (c[0] === "ats") return `<td class="num" data-label="${c[1]}">${recStr(t.ats)}</td>`;
        if (c[0] === "ou") return `<td class="num" data-label="${c[1]}">${recStr(t.ou)}</td>`;
        return `<td class="num ${["adjo", "adjd", "adjt", "trank"].includes(c[0]) ? "tvcol" : ""}" data-label="${c[1]}">${c[0] === "trank" ? (v == null ? "—" : Math.round(v)) : num(v)}</td>`;
      };
      h += `<tr><td data-label="Team">${teamDot(t.abbr)}<b>${esc(t.abbr)}</b> <span class="muted small">${esc(t.conf || "")}</span></td><td class="num" data-label="G">${s ? s.g : t.season ? "—" : 0}</td>${TCOLS.map(cell).join("")}</tr>`;
    }
    h += `</tbody></table></div>`;
    if (!rows.length) h += `<div class="body muted">No teams for that filter${T.span !== "season" ? ` (a team needs more than ${T.span === "l5" ? 5 : 10} games for that window)` : ""}.</div>`;
    h += `<div class="body small muted">${d.team_games || 0} games of team box scores. The first columns are our own numbers from Power 4 games only (not opponent-adjusted; a mid-major's sample is small). AdjO, AdjD, AdjT and T-Rank (shaded) are Barttorvik's, adjusted for opponent and covering every Division I team.
      ${tv.unmatched && tv.unmatched.length ? `Teams not matched to a Barttorvik name: ${esc(tv.unmatched.join(", "))}.` : ""}</div></div>`;

    if (done.length) {
      h += `<div class="panel"><h3>Recent finals against the line</h3><div class="scroll"><table class="ptable"><thead><tr><th>Game</th><th class="num">Score</th><th class="num">Spread</th><th class="num">ATS</th><th class="num">Total</th><th class="num">O/U</th></tr></thead><tbody>` +
        done.map((m) => `<tr><td data-label="Game">${teamDot(m.away)}<b>${esc(m.away)}</b> ${m.neu ? "vs" : "@"} ${teamDot(m.home)}<b>${esc(m.home)}</b> <span class="muted small">${esc(fmtDate(m.date))}</span></td><td class="num" data-label="Score">${m.as ?? "—"}–${m.hs ?? "—"}</td>
          <td class="num" data-label="Spread">${m.sp != null ? `${esc(m.home)} ${sgn(m.sp)}` : "—"}</td><td class="num" data-label="ATS">${m.ats === "home" ? esc(m.home) : m.ats === "away" ? esc(m.away) : m.ats ? "push" : "—"}</td>
          <td class="num" data-label="Total">${m.tot != null ? n1(m.tot) : "—"}</td><td class="num" data-label="O/U">${m.ou ? m.ou[0].toUpperCase() + m.ou.slice(1) : "—"}</td></tr>`).join("") + `</tbody></table></div></div>`;
    }
    return h;
  }
  function bindTeams() {
    document.querySelectorAll("[data-tspan]").forEach((b) => b.addEventListener("click", () => { T.span = b.dataset.tspan; render(); }));
    document.querySelectorAll("[data-tconf]").forEach((b) => b.addEventListener("click", () => { T.conf = b.dataset.tconf; render(); }));
    document.querySelectorAll("[data-tsort]").forEach((b) => b.addEventListener("click", () => {
      const k = b.dataset.tsort;
      if (T.sort === k) T.dir *= -1;
      else { T.sort = k; const c = TCOLS.find((x) => x[0] === k); T.dir = k === "name" || (c && c[4]) ? 1 : -1; }
      render();
    }));
  }

  // ---------- Log & sources ----------
  function viewLog() {
    const run = D.cbb_run;
    const label = { ok: ["ok", "OK"], failed: ["out", "Failed"], no_key: ["dtd", "Waiting for API key"], skipped: ["other", "Skipped"] };
    const names = { results_yesterday: "yesterday's games", games_today: "today's games", games_tomorrow: "tomorrow's games", boxscores: "box scores", teamstats: "team box scores", torvik: "Barttorvik ratings", projlog: "model projections", colors: "team colors", props: "points props" };
    let h = `<div class="grid2"><div class="panel"><h3>Last college data pull</h3><div class="body">`;
    if (run) {
      h += `<div class="kv"><div>Finished</div><div>${fmtTime(run.finished_at)} (${ago(run.finished_at)})</div><div>Game date</div><div>${fmtDate(run.game_date)}</div>
        <div>Power 4</div><div>${esc((run.power4 || []).join(", "))}${run.p4_mode === "both" ? " (both teams)" : " (either team)"}</div>`;
      for (const [k, v] of Object.entries(run.sources || {})) {
        const [cls, txt] = label[v] || ["other", v];
        const f = D.cbb_run && D.cbb_run[k];
        h += `<div>${esc(names[k] || k)}</div><div><span class="st ${cls}">${esc(txt)}</span>${k === "projlog" && f && f.logged != null ? ` <span class="muted small">${f.logged} logged this run</span>` : ""}${(k === "boxscores" || k === "teamstats") && f && f.new_games != null ? ` <span class="muted small">${f.new_games} new games${f.queued > f.new_games ? `, ${f.queued - f.new_games} queued` : ""}</span>` : ""}</div>`;
      }
      h += `</div>`;
      const pr = run.props;
      if (pr) {
        h += `<div class="kv" style="margin-top:8px">` + Object.entries(pr.credits || {}).map(([k, v]) => `<div>PropLine requests left today</div><div>${v ?? "?"}</div>`).join("") +
          (pr.events != null ? `<div>Odds events seen</div><div>${pr.events} <span class="muted small">(${pr.p4_events} matched to Power 4 games)</span></div>` : "") + `</div>`;
      }
    } else h += NA("Run summary not found. The first college run may still be in progress.");
    h += `</div></div><div class="panel"><h3>Odds events with no ESPN match</h3><div class="body small">`;
    const um = (run && run.props && run.props.unmatched) || [];
    h += um.length ? `<p class="muted">The books list these, but none matched a game on ESPN's scoreboard (yesterday–tomorrow). Usually they are Division II/III or far-off games. If a Power 4 game shows up here, its team name needs an alias in <code>cbb_tracker/teams.py</code>.</p><ul class="nolines">${um.map((u) => `<li>${esc(u)}</li>`).join("")}</ul>`
      : `<p class="muted">None this run.</p>`;
    h += `</div></div></div>${propsLog(D.cbb)}
      <div class="panel"><h3>Sources</h3><div class="body"><table class="stable"><thead><tr><th>Data</th><th>Source</th><th>Notes</th></tr></thead><tbody>
        <tr><td data-label="Data">Schedule, scores, rankings, conferences</td><td data-label="Source">ESPN men's college basketball scoreboard feed</td><td class="note">Unofficial, undocumented endpoint; may change without notice. Power 4 = the conference ESPN lists for each team.</td></tr>
        <tr><td data-label="Data">Box scores, rosters</td><td data-label="Source">ESPN game summary and roster feeds</td><td class="note">Same caveat. Disney's Terms of Use limit use to personal, noncommercial use and bar automated access.</td></tr>
        <tr><td data-label="Data">Team pace and four factors</td><td data-label="Source">Computed here from ESPN's player box scores (shots, free throws, rebounds, turnovers summed per team)</td><td class="note">Same ESPN caveat. ESPN's separate "team turnovers" line is not included, so turnovers can read slightly low.</td></tr>
        <tr><td data-label="Data">Opponent-adjusted offense, defense, tempo</td><td data-label="Source"><a href="https://barttorvik.com/">Barttorvik (T-Rank)</a> team results CSV, saved once a day</td><td class="note">Public file; no terms of use found, so confirm with the site before any use beyond personal. The file's format can change.</td></tr>
        <tr><td data-label="Data">Player points lines</td><td data-label="Source"><a href="https://prop-line.com/docs">PropLine</a></td><td class="note">DraftKings and FanDuel, points only (1 request per game pulled). Shares the NBA's daily request limit; the NBA pre-game pulls are never starved.</td></tr>
      </tbody></table></div></div>`;
    return h;
  }

  // ---------- Guide ----------
  function viewGuide() {
    return `<div class="panel"><h3>How the college board works</h3><div class="body guide">
      <p><b>What's tracked.</b> Power 4 games (ACC, Big Ten, Big 12, SEC), and only <b>player points</b>. By default a game counts when at least one team is Power 4, so a Power 4 team against a mid-major is included; the Log tab shows which setting is live. Conferences come from ESPN's current membership. Ranks (#) are ESPN's AP-style ranks for the top 25.</p>
      <p><b>Player lines.</b> DraftKings and FanDuel points props from PropLine, pulled <b>once per game, at 8:00 AM Central</b> on game day (re-checked about hourly until the books post them, up to tip). Books post college props for only some games, so many games show under "No points lines". That morning line is the one graded; it is not updated later, so it can differ from the closing line. DraftKings is shown and graded; FanDuel is used when DraftKings has no line for that player.</p>
      <p><b>Game lines.</b> Each game's spread (shown for the home team) and total come from the same books, captured at <b>8:00 AM Central</b> and again about <b>1 hour before tip</b>. The header shows the latest capture, with ▲/▼ for the move since 8 AM. They are for context only and are not graded.</p>
      <p><b>Grading.</b> Once the game is final, the player's actual points from ESPN's box score are compared with the line: over, under or push. A player with a line who didn't play is <i>void</i>. Results hides voids and pushes, like the NBA.</p>
      <p><b>AVG / L5 / HIT / Trend.</b> Same as the NBA tab (season average, last-5 average, how many of the last ${HIT_N} games went over <i>today's</i> line (not the lines he had in those games; games with no line are simply marked "no line" in the game log), last ${TREND.lastN} vs season ±${TREND.pct}%), but computed over the games Dime tracks: Power 4 games since opening night (Nov 2). A mid-major player's numbers only include his games against Power 4 teams, and a Power 4 player's games against other opponents (such as Division II exhibitions) aren't counted.</p>
      <p><b>Players with "no games yet"</b> have a line but no tracked box score (first game, a transfer or a freshman). They're matched to ESPN's roster; stats appear after their first game.</p>
      <p><b>Teams tab.</b> <i>Our numbers</i> (Pace through dFTr) are summed from ESPN box scores over the Power 4 games Dime tracks, so they are raw, not opponent-adjusted. Possessions = FGA - OREB + TO + 0.475 x FTA, averaged across both teams; Pace is per 40 minutes (overtime is scaled out). ORtg and DRtg are points per 100 possessions; eFG%, TO%, OR% and FTr are the four factors, with the d-prefixed columns showing what opponents did against the team. Last 10 and Last 5 use only that team's most recent games. <i>Barttorvik's numbers</i> (AdjO, AdjD, AdjT, T-Rank) are adjusted for opponent quality across all Division I and are saved once a day.</p>
      <p><b>Market vs model.</b> Model score = both teams' adjusted offense against the other's adjusted defense, at a pace of home tempo x away tempo / league tempo. The margin is stretched by ${(TD() && TD().params && TD().params.stretch) || 1.2}, and the home team gets a ${(TD() && TD().params && TD().params.hca) || 3.5}-point swing unless ESPN lists the game as neutral-site. The lean is model minus market: for the spread, the side the model likes more than the market; for the total, over or under. It is a comparison for context, not a pick. Each game\'s projection is frozen before tip for every model version (kept in <code>data/cbb/projections_v2.csv</code>) and scored against the final result on the Teams tab scorecard; a version is never edited once it has logged projections. ATS and O/U records use the latest captured line, DraftKings first.</p>
      <p class="muted">Data quality: ESPN's feeds are unofficial and can change. Team and player names are matched between ESPN and the sportsbooks by name; anything unmatched is listed in the Log tab. Research tool only — not betting advice.</p>
    </div></div>`;
  }

  window.DIME_CBB = {
    render(tab, arg, sub) {
      if (tab !== "player") P.subFrom = "";
      if (tab === "player") return window.STIX_PROPS.render("player", arg, sub);
      if (!tab || tab === "board") return viewBoard();
      if (tab === "teams") return viewTeams();
      if (tab === "results") return viewResults();
      if (tab === "log") return viewLog();
      if (tab === "guide") return viewGuide();
      return null;
    },
    bind(tab, arg) { if (tab === "teams") bindTeams(); else window.STIX_PROPS.bind(tab, arg); },
  };
})();
