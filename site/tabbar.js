"use strict";
// Tabs: Board, Results, Signals, Defense and More+ (college: Slate, Rundown, Teams, Players, More+). On phones they float at the bottom, as on Stix;
// everything else is in the More+ menu. app.js calls DIME_TABS.draw(mode, active page) on every screen change.
(function () {
  const TABS = {
    nba: { main: [["board", "Board"], ["results", "Results"], ["signals", "Signals"], ["defense", "Defense"]], more: [["picks", "My picks"], ["account", "Account"], ["log", "Log & sources"], ["guide", "Guide"]] },
    cbb: { main: [["board", "Slate"], ["rundown", "Rundown"], ["teams", "Teams"], ["players", "Players"]], more: [["results", "Results"], ["account", "Account"], ["log", "Log"], ["guide", "Guide"]] },
  };
  const ICON = {
    board: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M12 5v14M7.5 9v6M16.5 9v6"/>',
    rundown: '<path d="M4 4.5h16v15H4zM8 9h8M8 12.5h8M8 16h5"/>',
    results: '<path d="M4 6.5l1.5 1.5L8.5 5M4 12.5l1.5 1.5 3-3M4 18.5l1.5 1.5 3-3M12 7h8M12 13h8M12 19h8"/>',
    signals: '<g fill="currentColor" stroke="none"><rect x="3" y="13" width="4.6" height="8" rx="1.5"/><rect x="9.7" y="8" width="4.6" height="13" rx="1.5"/><rect x="16.4" y="3" width="4.6" height="18" rx="1.5"/></g>',
    defense: '<path d="M12 3l7.5 2.8v5.4c0 4.6-3.1 7.9-7.5 9.8-4.4-1.9-7.5-5.2-7.5-9.8V5.8z"/>',
    teams: '<circle cx="9" cy="8.5" r="3.2"/><path d="M3 19c0-3.3 2.7-5.5 6-5.5s6 2.2 6 5.5M15.5 5.6a3.2 3.2 0 0 1 0 5.8M17.5 14c2.1.7 3.5 2.5 3.5 5"/>',
    players: '<circle cx="12" cy="8" r="3.8"/><path d="M4.5 20c0-4 3.3-6.5 7.5-6.5s7.5 2.5 7.5 6.5"/>',
    more: '<path d="M4 7h16M4 12h16M4 17h16"/>',
  };
  const svg = (k) => `<svg class="tb-ic" viewBox="0 0 24 24" aria-hidden="true">${ICON[k]}</svg>`;
  const nav = document.getElementById("tabs"), menu = document.getElementById("more-menu"), hdr = document.querySelector("header.top"), status = document.getElementById("status");
  const phone = window.matchMedia("(max-width: 760px)");
  const btn = () => document.getElementById("more-btn");
  function close() { menu.hidden = true; if (btn()) btn().setAttribute("aria-expanded", "false"); }
  function draw(mode, active) {
    const t = TABS[mode], pre = mode === "cbb" ? "#/cbb/" : "#/", inMore = t.more.some(([k]) => k === active);
    nav.innerHTML = t.main.map(([k, l]) => `<a href="${pre}${k}" data-tab="${k}" class="${k === active ? "on" : ""}"${k === active ? ' aria-current="page"' : ""}>${svg(k)}<span>${l}</span></a>`).join("") +
      `<button type="button" id="more-btn" class="${inMore ? "on" : ""}" aria-haspopup="true" aria-expanded="false" aria-controls="more-menu">${svg("more")}<span>More+</span></button>`;
    menu.innerHTML = t.more.map(([k, l]) => `<a href="${pre}${k}" class="${k === active ? "on" : ""}">${esc(l)}</a>`).join("");
    close();
  }
  document.addEventListener("click", (e) => {
    if (e.target.closest("#more-btn")) {
      const open = menu.hidden, r = btn().getBoundingClientRect();
      menu.hidden = !open; btn().setAttribute("aria-expanded", String(open));
      if (!phone.matches) { menu.style.top = `${r.bottom + 6}px`; menu.style.left = `${r.left}px`; } else menu.style.top = menu.style.left = "";
    } else if (!menu.hidden) close();
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !menu.hidden) { close(); btn().focus(); } });
  // A fixed bar inside the sticky, blurred header can drift on iPhone (learned on Stix), so on phones it sits directly under <body>.
  function place() { if (phone.matches) { document.body.append(menu, nav); } else { hdr.insertBefore(nav, status); hdr.insertBefore(menu, status); } }
  phone.addEventListener("change", place); place();
  // Hide the bar while typing so the keyboard can't strand it mid-screen.
  const field = (el) => el && el.matches && el.matches("input, select, textarea");
  document.addEventListener("focusin", (e) => { if (phone.matches && field(e.target)) document.body.classList.add("kb-open"); });
  document.addEventListener("focusout", () => setTimeout(() => { if (!field(document.activeElement)) document.body.classList.remove("kb-open"); }, 250));
  window.DIME_TABS = { draw };
})();
