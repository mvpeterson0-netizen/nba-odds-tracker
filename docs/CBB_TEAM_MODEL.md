# CBB team model: how it works

**Current version: 1.0** (2026-12-08). Code: `cbb_tracker/models.py` (the frozen version functions and registry), `cbb_tracker/projlog.py` (freezes
projections before tip), `cbb_tracker/model_score.py` (scoring), `cbb_tracker/team_metrics.py` (builds the site file).
Shown on the Teams tab as "Market vs model" and "Model scorecard". Output file: `site/data/cbb_teams.json` (fields `model_version`, `scorecards`).

This is a deliberately small model. It is a comparison tool, not a bet-picker. Its projections are frozen before tip and scored forward
(section 7), but there is no track record yet. Every number in it can be traced to one of the inputs below.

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
- No backtest: Barttorvik snapshots only exist from the day we started saving them, so the only fair score is forward from the day each version ships.

## 6. Known weak points to check first

1. Whether the 3.5-point home swing is right, and whether Barttorvik's ratings already include some of it (would double-count).
2. Averaging the two tempos (alternatives exist, such as multiplying relative to the league average).
3. Using the latest daily snapshot, which may not include games finished that day.
4. Name matching between ESPN and Barttorvik: unmatched teams are listed on the Teams tab and produce no model numbers.

## 7. How versions are managed and scored

**Registry.** Every version lives in `cbb_tracker/models.py` as a frozen function plus its parameters. A version is **never edited** once it has
logged a projection. Any change to a formula, a parameter or an input is a new version, registered alongside the old one. `tests/test_cbb_projlog.py`
pins v1.0's output, so an accidental edit fails the tests. `CURRENT` is only the version the site displays.

**Shadow mode.** Every registered version is logged for every game, every run. When v1.1 ships, v1.0 keeps collecting results beside it, so the two are
compared on the same games. A new version is logged only from the day it ships: nothing is back-filled.

**The projection log** (`data/cbb/projections.csv`, append-only, written by `cbb_tracker/projlog.py` at the end of each run):

- One row per (game, model version, stage). Stages: `morning` (the 8 AM line) and `pregame` (the capture about 1 hour before tip).
- Written only while the clock is before the game's start, only once per (game, version, stage), only when both teams match a Barttorvik rating.
  A projection that couldn't have been made in advance is never written.
- Each row stores the market line used, the ratings used (adjoe, adjde, adjt for both teams and the league average), the Barttorvik file date,
  and the projection, so any row can be re-derived and a later version can be run on exactly the same inputs.

**Scoring rules** (`cbb_tracker/model_score.py`, declared 2026-12-08 before any result existed; change them only by adding a new scorecard, never to
improve a record):

- One row per game per version: the `pregame` projection if there is one, else the `morning` one. Only games that are now final.
- **Accuracy:** average miss (in points) of the model and of the market against the actual margin and total, on the same games. To be useful as a
  predictor the model's miss has to be smaller than the market's. Bias = mean of (actual - prediction).
- **Leans:** spread lean = the side the model likes more than the market; total lean = Over or Under. A lean wins if that side covers or that total
  hits. Pushes are counted apart and left out of the win %. Buckets are cumulative by lean size: spread at least 0 (any), 2 and 4 points;
  total at least 0, 3 and 6 points. These buckets are fixed so no cut is chosen after seeing results.
- Break-even at -110 is 52.4%. Each record shows a 95% interval (Wilson). With few games the interval is wide, and a record is not evidence until the
  interval sits clear of 52.4%.

**Process for a change.** Propose it here (what, why, what we expect it to change), build it as a new version on a branch, preview, merge. Add a row to
the change log below. Do not tune a version on the games it is being scored on.

## 8. Change log

| Version | Date | Change | Why |
|---|---|---|---|
| 1.0 | 2026-12-08 | First version: Barttorvik adjusted ratings, average tempo, 3.5-point home swing. Projection logging for scoring starts with the first scheduled run after the log shipped on 2026-12-08 (it needs a saved Barttorvik file first; games that had already tipped are not logged). | Smallest model that uses opponent-adjusted data. |

## 9. Next

- Let the log run for a few weeks before reading the scorecard; early records will be noise.
- Candidates to test as new versions (ideas, not commitments): fit `hca` from results; recency-weighted ratings; neutral-site flag;
  multiplicative tempo; using our own box-score pace and four factors as inputs. Each would be built as a separate version and scored in parallel with v1.0.
