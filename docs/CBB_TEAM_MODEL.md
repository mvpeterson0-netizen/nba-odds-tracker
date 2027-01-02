# CBB team model: how it works

**Current version: 2.0** (2026-12-24; v1.0 keeps being logged and scored beside it). Code: `cbb_tracker/models.py` (the frozen version functions and registry), `cbb_tracker/projlog.py` (freezes
projections before tip), `cbb_tracker/model_score.py` (scoring), `cbb_tracker/team_metrics.py` (builds the site file).
Shown on the Teams tab as "Market vs model" and "Model scorecard". Output file: `site/data/cbb_teams.json` (fields `model_version`, `scorecards`).

This is a deliberately small model. It is a comparison tool, not a bet-picker. Its projections are frozen before tip and scored forward
(section 7). v1.0's first 180 games are reviewed in section 10; v2.0 has no forward record yet. Every number in it can be traced to one of the inputs below.

## 1. What it answers

For each Power 4 game with a captured spread and total, it estimates a score, then shows the difference from the market:

- **Model spread** and **model total**: what the ratings imply.
- **Lean (spread)**: which side the model likes more than the market, and by how many points.
- **Lean (total)**: whether the model total is above (Over) or below (Under) the market total, and by how many points.

## 2. Inputs and where each comes from

| Input | Source | Stored in | Refreshed |
|---|---|---|---|
| Adjusted offense (`adjoe`), adjusted defense (`adjde`), adjusted tempo (`adjt`) per team | Barttorvik team results CSV (`barttorvik.com/<season>_team_results.csv`) | `data/cbb/torvik/<date>.csv` | Once a day, first run at or after 9 AM Eastern |
| Market spread and total | PropLine, DraftKings first then FanDuel | `data/cbb/line_captures.csv` | 8 AM Central and about 1 hour before tip |
| Schedule, scores, team names | ESPN scoreboard | `data/cbb/games.json` | Every run |
| Our own pace and four factors (display only, **not used by the model**) | ESPN player box scores summed per team | `data/cbb/team_games.csv` | Every run |
| Box scores for Division I games without a Power 4 team (national ranks only, **not used by the model**) | ESPN player box scores summed per team | `data/cbb/d1_games.csv` | Every run |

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

## 3b. What version 2.0 changes

Same ratings and same efficiency formula. Four differences:

1. **Team matching.** ESPN names go through an explicit alias list (`torvik.ESPN_NAMES`) before the name-prefix rule, and a prefix match that lands on a different school is refused. v1.0 keeps its original matcher.
2. **Possessions** = `adjt`_H x `adjt`_A / league average `adjt` (v1.0: plain average).
3. **Margin** = 1.2 x (raw home points - raw away points) + home swing (v1.0: no stretch). The total is not stretched.
4. **Home swing** = 3.5 points, or 0 when ESPN flags the game as neutral-site.

Home points = (total + margin) / 2, away points = (total - margin) / 2.
Worked example, same made-up teams, league tempo 68: `poss` = 70 x 66 / 68 = 67.94; raw 77.90 and 66.45; margin = 1.2 x 11.45 + 3.5 = **17.2**; total = **144.4**.

## 4. Parameters

| Name | Value | Status |
|---|---|---|
| `hca` (home-court swing, points) | 3.5 | Kept from v1.0. The 186-game fit gave 3.9 against the market (standard error 0.35) and 5.3 against results (1.8), so 3.5 is plausible but maybe low. |
| `stretch` (v2.0 only) | 1.2 | Fitted to 186 games, 2026-12-09 to 12-23: 1.19 against the pregame market spread (standard error 0.02), 1.18 against results (0.09). May drift toward 1 as the season goes on. |
| `minutes` (game length used for pace) | 40 | Fixed by the sport. |

## 5. What the model does not do

- No injuries or lineups (we have no pregame availability data for college).
- No recency weighting: it uses Barttorvik's season ratings as published that morning.
- Neutral sites: v1.0 ignores them; v2.0 uses ESPN's flag, which also covers games in a team's home city but not its own arena.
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

**The projection log** (`data/cbb/projections_v2.csv` from v2.0's ship date, `data/cbb/projections.csv` before it; append-only, written by `cbb_tracker/projlog.py` at the end of each run):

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
| 2.0 | 2026-12-24 | Alias team matching, multiplicative tempo, margin stretch 1.2, no home swing at neutral sites (section 3b). Separate data fix, all versions: the market spread is now always the ESPN home team's. | Section 10. |

## 9. Next

- Judge v2.0 only on games logged after it ships, beside v1.0 on the same games. About 180 games is not enough to separate either from the market.
- Conference play is a different mix. On the 40 Power 4 v Power 4 games the market-fitted stretch was a little lower (1.15) and the home swing smaller (2.4). Recheck both after several weeks of conference games.
- Still untested ideas: injuries, recency weighting, rest and travel.

## 10. v1.0 review (180 games, 2026-12-09 to 12-23)

**Record, after the spread-sign fix below:** spread miss 10.5 points against the market's 9.8; total miss 13.8 against 13.4. Spread leans 93-86 (52.0%), 38-39 at 4+ points. Total leans 88-92 (48.9%), 20-14 at 6+ points. None of it is distinguishable from a coin flip. As first published, the scorecard said 95-84 and a market miss of 10.5, which wrongly showed the model level with the market.

**Where it missed most**

| Finding | Evidence | Likely cause |
|---|---|---|
| Blowouts too close | Favorites of 35+ (16 games) beat v1.0 by 11.5 points on average; 25 to 35 (54 games) by 5.7. Close games showed no such miss. | Ratings are compressed. My guess is that early-season ratings lean on preseason expectations; I have not confirmed how Barttorvik does this. |
| Wrong school's ratings | 4 games: Cal Baptist got California's, FIU got Florida's, USC Upstate got South Carolina's. Spread leans of 10 to 27 points. 6 more games had no projection. | Name-prefix matching. |
| Neutral sites | 42 games: the listed home team did 4.3 points worse than v1.0 said. | Full home swing given to a team not at home. |
| Fast and slow totals | Pace 70+ (36 games): 6.4 points too low. Under 66.5 (28 games): 4.4 too high. | Averaging two tempos halves how far each is from normal. |
| Graded with the wrong sign | 8 games (38 on the season, which also affected ATS records and the Board). | The odds feed listed home and away the other way round from ESPN. A data bug, not a model miss. |

**v2.0 on the same period** (186 games; a look back, not a forward record): spread miss 9.8 against the market's 9.7, total miss 13.4 against 13.3. On the 180 games v1.0 logged, the spread miss falls from 10.5 to 9.9. With the stretch and home swing refitted leaving out each day in turn, it is also 9.9. The improvement over v1.0 is 0.6 points, 95% interval -0.4 to +1.7, so it is likely but not proven.

**What this does not show:** an edge. v2.0 is closer to the market, so it disagrees less: 4+ point spread leans drop from 77 to 19. In the look back those leans went 8-11, and all leans went 100-86. The four changes were chosen after seeing these games.
