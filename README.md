# Dime (nba-odds-tracker)

**App:** https://mvpeterson0-netizen.github.io/nba-odds-tracker/ — NBA player props board, player
pages, results, games, odds, standings and injuries. Same layout as the Stix NFL tracker.

**Install on a phone:** iPhone — open the link in Safari → Share → **Add to Home Screen**.
Android — open in Chrome → ⋮ menu → **Install app** (or **Add to Home screen**). It opens full
screen with the Dime icon. Icons live in `site/icons/dime-*.png`; the original artwork is
`site/icons/dime-logo.png`.

Collects NBA games, results, standings and injuries on a schedule, with sportsbook
odds layered on once an API key is added. Runs in GitHub Actions and commits JSON
snapshots to `data/`.

## Data sources

| Data | Source | Key needed |
| --- | --- | --- |
| Today's games, yesterday's results, standings, injuries | ESPN public JSON endpoints | No |
| Player updates (notes icon): ESPN status notes, player-tagged ESPN headlines | ESPN public JSON endpoints (injuries + league news, 1 extra request per run) | No |
| Rebound chances, potential assists (Board) | [SportsDataverse](https://sportsdataverse.org) copy of NBA.com tracking, on GitHub (CC BY 4.0) | No |
| Sportsbook odds (moneyline, spread, total) | [PropLine](https://prop-line.com/docs) | Yes — `PROPLINE_API_KEY` |

ESPN's endpoints are **unofficial and undocumented**; field names can change without
notice. Parsers read every field defensively, and one failing source doesn't stop the
others. The scoreboard sometimes includes an ESPN consensus line (`espn_line`) — useful
as a placeholder, not a substitute for the odds feed.

### Board volume numbers

The Board (`site/gameboard.js`) shows the volume behind each stat for a player's last 5 games.

- Points: field goal and free throw attempts, from ESPN box scores (`data/player_games.csv`; college in `data/cbb/shots.csv`,
  written by `cbb_tracker/shots.py`, with games before Dec 24, 2026 loaded once from SportsDataverse's ESPN box scores).
- Rebounds and assists: rebound chances and potential assists, from `nba_tracker/tracking.py` into `data/tracking/`. Checked
  hourly; the source refreshes once a morning and runs about a day behind. Potential assists are published only as season
  totals, so a game's number is the change between two reads, kept only when it matches the box score. Blanks are not guessed.

### Player updates (notes icon)

A notes icon next to a player's name on the Board and player page opens his updates: ESPN's status
note, ESPN headlines tagged with him (last 7 days, newest 3), roster moves (on a different team's ESPN
roster than in his last box score) and role changes from his team's most recent game (4+ games played;
minutes 10+ away from his prior average, or a bench/starter switch). Red = something Dime first saw
in the last 24 hours. Built by `nba_tracker/updates.py` into `data/latest/updates.json`; first-seen
times live in `data/updates_seen.json`, headlines in `data/espn_news.json` (overwritten each run).
A news failure keeps the previous file and never stops a run. Same risks as Stix: ESPN's endpoints have
no SLA and can change or be blocked, and Disney's Terms of Use limit use to personal, noncommercial use
and bar automated access.

## College basketball (CBB)

The **NBA | CBB** toggle in the header opens a sister section for **Power 4 games** (ACC, Big Ten, Big 12, SEC): a **Slate** of
each day's games with market and model spread/total, a **matchup page** per game, Teams, Players (**player points** only),
Results, Log and Guide. Slate and matchup page: `site/slate.js`; college look: `site/stage.css` (scoped to `body.cbb`), fonts in
`site/fonts/` with their licenses. A game with no captured line yet may show ESPN's DraftKings number marked as early; it is never graded. Bet buttons for spreads and
totals come from `data/cbb/game_links.csv` (newest FanDuel and DraftKings price and slip link per game, rewritten on every pull). Code is in `cbb_tracker/`, data in
`data/cbb/`, front end in `site/cbb.js`; it runs as its own step after the NBA pull, so a college failure never stops NBA data.

- Games, rankings, conferences, box scores, rosters: ESPN men's college basketball feeds. Power 4 comes from each team's ESPN
  `conferenceId` (2 ACC, 7 Big Ten, 8 Big 12, 23 SEC). `P4_MODE` in `cbb_tracker/espn.py`: `"either"` (default; a Power 4 team
  vs a mid-major counts) or `"both"` (Power 4 vs Power 4 only).
- Player points: PropLine `basketball_ncaab`, `player_points`, DraftKings/FanDuel, pulled **once per game, at 8 AM Central**
  (retried about hourly until the books post them, up to tip), from the same request as the spreads and totals. That morning
  line is the graded line; set `PROP_PULLS = ("morning", "pregame")` in `cbb_tracker/props.py` to add a pull ~1 h before tip.
- Game spreads and totals (`cbb_tracker/lines.py`): one bulk `/odds` call (player points, spreads and totals; 1 request however many games it
  returns) at **8 AM Central** and again when a Power 4 game is within ~70 min of tip. Shown beside each game, with the move
  since 8 AM; not graded. Raw rows: `data/cbb/line_captures.csv`, calls: `lines_log.csv`.
- Requests come from the same PropLine key as the NBA (free plan: 1,000 a day); college always leaves a cushion for the NBA pre-game pulls.
- ESPN and PropLine spell some schools differently. Odds events matching no ESPN game are listed in the CBB Log tab;
  add an alias in `cbb_tracker/teams.py` if a Power 4 game appears there.
- Local: `python -m cbb_tracker` (needs network), `python -m cbb_tracker.build data/cbb site/data`.

## Output

```
data/latest/<name>.json                # most recent pull, overwritten each run
data/history/<YYYY-MM-DD>/<name>.json  # daily archive (same-day runs overwrite)
```

Files: `games_today`, `results_yesterday`, `standings`, `injuries`, and `odds` (only
once the key exists). Each is `{fetched_at, source, count, ..., rows: [...]}`.
"Today" is the US Eastern date, matching how the NBA schedules games.

## Schedule

`.github/workflows/update-data.yml` runs tests, collects data, commits it, and redeploys the
site to GitHub Pages. NBA player props and game lines are pulled at **7:00 AM Central** on game day
and again **about 1 hour before each tip** (the graded line). College is different: see the College basketball section. GitHub's own schedule is
best-effort, so an external trigger should call the workflow's "Run workflow" (dispatch) API
every 15 minutes or slower. Only the first call in each time slot does a run (Central: hourly 6 AM-2 PM, half-hourly 2-11 PM, every 3 hours overnight; code pushes and the
"force" box on Run workflow always do). From the morning pull until tip, every run also refreshes the lines (`nba_tracker/refresh.py`):
changes are kept in `data/refresh/` and `data/cbb/refresh/`, the graded line stays the pull about 1 hour before tip,
and the interval stretches on big slates to stay inside PropLine's daily request limit. If a source fails, the rest still publish and the run is marked
failed; the site shows a warning banner.

## Adding the odds key

1. Repo → **Settings → Secrets and variables → Actions → New repository secret**
2. Name: `PROPLINE_API_KEY`, value: your key
3. Next run picks it up automatically — no code change.

Each odds call is one request against the daily limit, and one call returns every game in a sport (`nba_tracker/bulk.py`).
Dime counts its own requests in `data/refresh/usage.json` and stops optional pulls at `DAILY_CAP` (300 a day), because Stix uses the
same key. The NBA's graded pre-game pull is never stopped by that cap.
The quota left is saved in `data/latest/odds.json` under `quota`.

## Run locally

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest -q
python -m nba_tracker                     # today
python -m nba_tracker --date 2026-10-21   # a specific date
PROPLINE_API_KEY=xxx python -m nba_tracker    # include odds
```


## Research thesis registry

Dime keeps a versioned NBA research registry in `data/research/theses.json`. The standing intake policy is documented in `THESIS_INTAKE.md`.

When an authorized coding assistant (ChatGPT, Claude Code, or another repo-aware agent) is used to discuss a concrete, testable NBA prop hypothesis, it should check the registry for duplicates and append a new immutable `NBA-TH-###` entry without requiring a separate “add this thesis” prompt. Registering a thesis does **not** change the live app model, thresholds, or data-collection spend by itself.

The registry is copied into the deployed site and shown at the bottom of the NBA **Results** tab. Dime currently has no authenticated admin layer, so this display is public. Do not put confidential research content in the registry until server-enforced admin access is added.

## Accounts and My picks

Dime shares Stix's Supabase project, so one Google sign-in works in both apps. The sign-in, 21+ confirmation and unit size are shared;
picks and usage counts live in Dime's own `dime_*` tables. Access rules and the lock at tip are enforced by the database
(`supabase/001_dime_accounts.sql`, tested by `tests/test_accounts_sql.py` where Postgres is installed).

One-time setup, before the app update goes live:

1. Supabase > SQL Editor: run `supabase/001_dime_accounts.sql`, then `select public.dime_new_sync_key();` and copy the key it shows.
2. This repository > Settings > Secrets and variables > Actions: save that key as `DIME_SYNC_KEY`. It can only write Dime's tip times.
3. Google Cloud > the Stix sign-in client > Authorized JavaScript origins: add the site's address (scheme and host only).
4. Supabase > Authentication > URL Configuration > Redirect URLs: add the site's full address (used by the backup sign-in).

### Admin page

`#/admin` (linked from Account for admins) shows visitors, screens, buttons and the people signed in to Dime. Run `supabase/002_dime_admin.sql` once in
Supabase > SQL Editor to turn it on. Admins are the accounts in Stix's `admins` table.
