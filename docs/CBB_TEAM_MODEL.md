# CBB team model: how it works

**Current version: 1.0** (2026-12-08). Code: `cbb_tracker/team_metrics.py` (`MODEL_VERSION`, `PARAMS`, `project()`).
Shown on the Teams tab as "Market vs model". Output file: `site/data/cbb_teams.json` (field `model_version`).

This is a deliberately small model. It is a comparison tool, not a bet-picker: it has not been tested against results.
Every number in it can be traced to one of the inputs below.

## 1. What it answers

For each Power 4 game with a captured spread and total, it estimates a score, then shows the difference from the market:

- **Model spread** and **model total**: what the ratings imply.
- **Lean (spread)**: which side the model likes more than the market, and by how many points.
- **Lean (total)**: whether the model total is above (Over) or below (Under) the market total, and by how many points.

## 2. Inputs and where each comes from

| Input | Source | Stored in | Refreshed |
|---|---|---|---|
| Adjusted offense (`adjoe`), adjusted defense (`adjde`), adjusted tempo (`adjt`) per team | Barttorvik team results CSV (`barttorvik.com/<season>_team_results.csv`) | `data/cbb/torvik/<date>.csv` | Once a day, first run at or after 9 AM Eastern |
| Market spread and total | The Odds API, DraftKings first then FanDuel | `data/cbb/line_captures.csv` | 8 AM Central and about 1 hour before tip |
| Schedule, scores, team names | ESPN scoreboard | `data/cbb/games.json` | Every run |
| Our own pace and four factors (display only, **not used by the model**) | ESPN player box scores summed per team | `data/cbb/team_games.csv` | Every run |

Adjusted means Barttorvik has already corrected for opponent quality across all of Division I. Offense and defense are points per
100 possessions against an average opponent; tempo is possessions per 40 minutes. Their exact adjustment method is Barttorvik's, and
I have not reviewed it. Whether those ratings already include a home-court adjustment is **unverified**.

## 3. The calculation (version 1.0)

Let H be the home team and A the away team.

1. **League average efficiency** `avg_eff` = the mean of `adjoe` across every team in the day's Barttorvik file.
2. **Possessions** `poss` = (`adjt`_H + `adjt`_A) / 2. A plain average of the two tempos.
3. **Raw points** for each side = (own `adjoe`) x (opponent `adjde`) / `avg_eff` x `poss` / 100.
   A team's offense is scaled by how good the opponent's defense is relative to average.
4. **Home court**: add `hca` / 2 to the home score and subtract `hca` / 2 from the away score (`hca` = 3.5, so a 3.5-point swing).
5. **Model margin** = home points - away points. **Model total** = home points + away points.
6. **Model spread** (shown in market form, home team) = -(model margin). A home team the model likes by 5 shows as `HOME -5.0`.
7. **Spread lean** = model margin + market home spread. Positive: the model likes the home side more than the market does.
   Negative: it likes the away side more. Example: model margin 5.0, market `HOME -3.5` gives +1.5, so the lean is HOME by 1.5.
8. **Total lean** = model total - market total. Positive: Over lean. Negative: Under lean.

If any of the four ratings or either tempo is missing for a team, no model numbers are shown for that game.

### Worked example (made-up ratings, not real teams)

Home: `adjoe` 118, `adjde` 96, `adjt` 70. Away: `adjoe` 108, `adjde` 103, `adjt` 66. `avg_eff` = 106.

- `poss` = (70 + 66) / 2 = 68
- Home raw = 118 x 103 / 106 x 68 / 100 = 77.97; plus 1.75 = **79.7**
- Away raw = 108 x 96 / 106 x 68 / 100 = 66.51; minus 1.75 = **64.8**
- Model margin = 15.0, so model spread = `HOME -15.0`. Model total = **144.5**
- If the market is `HOME -13.5` and total 147.5: spread lean = 15.0 + (-13.5) = +1.5 (HOME), total lean = 144.5 - 147.5 = -3.0 (Under).

## 4. Parameters

| Name | Value | Status |
|---|---|---|
| `hca` (home-court swing, points) | 3.5 | **Assumption.** Not fitted to our data. Needs checking against results. |
| `minutes` (game length used for pace) | 40 | Fixed by the sport. |

## 5. What the model does not do

- No injuries or lineups (we have no pregame availability data for college).
- No recency weighting: it uses Barttorvik's season ratings as published that morning.
- No neutral-site detection: every game gets the full home-court swing.
- No rest, travel, or schedule effects.
- Our own box-score numbers (pace, four factors, last 5 and last 10) are shown beside it but are **not inputs**.
- No grading yet: Barttorvik snapshots begin the day we started saving them, and projections are recomputed on each build, not stored.
  Until projections are logged by version, no version can be fairly scored.

## 6. Known weak points to check first

1. Whether the 3.5-point home swing is right, and whether Barttorvik's ratings already include some of it (would double-count).
2. Averaging the two tempos (alternatives exist, such as multiplying relative to the league average).
3. Using the latest daily snapshot, which may not include games finished that day.
4. Name matching between ESPN and Barttorvik: unmatched teams are listed on the Teams tab and produce no model numbers.

## 7. How we manage refinements

- Any change to a formula, a parameter, or an input bumps the version (`MODEL_VERSION`) and adds a row to the change log below,
  with the reason and what we expect it to change.
- A version's description in this file is never edited after the fact except to fix errors; the next version gets its own section.
- Do not judge a version by games it was tuned on. Plan: log each projection with its version and snapshot date at the pregame
  capture, then grade forward only. (Not built yet; see "Next".)
- Changes proposed here first, built on a branch, previewed, then merged.

## 8. Change log

| Version | Date | Change | Why |
|---|---|---|---|
| 1.0 | 2026-12-08 | First version: Barttorvik adjusted ratings, average tempo, 3.5-point home swing. | Smallest model that uses opponent-adjusted data. |

## 9. Next (not built)

- Log each projection (game, version, snapshot date, model margin and total, market line) at the pregame capture, so versions can be graded forward.
- Show model spread and total on the Board's game header (preview exists on a branch; not merged).
- Candidates to test as v1.1+ (ideas, not commitments): fit `hca` from results; recency-weighted ratings; neutral-site flag; multiplicative tempo.
