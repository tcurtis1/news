# College ratings contract

Live page (when S10 is wired): `https://news.yoyosup.com/sports/cfb/ratings` and `/sports/mcbb/ratings`.

There is no `sports.yoyosup.com` host. Do not add one. Do not add Next.js. This extends the existing News sports pages.

The live pages are `/sports/cfb/ratings` and `/sports/mcbb/ratings` on news.yoyosup.com.

## Sports and who is rated

| Page league | `sport` value | Rated teams on the page |
|-------------|----------------|-------------------------|
| `cfb` | `football` | `classification` is `fbs` (missing classification counts as rated) |
| `mcbb` | `basketball` | `classification` is `d1` or missing |

Every team that appears in a counted game is in the rating matrix, including FCS and non-D1. The page hides them. Elo starts at **1500** for rated teams and **1200** for everyone else. Those anchors still update after each game.

## Counted games

A game counts when `home_points` and `away_points` are not null and `is_forfeit` is false. Overtime points stay in the margin. Bye weeks add no equation.

Each game dict:

```text
home, away: school name strings
home_points, away_points: int
week: int or None
home_division, away_division: "fbs" | "fcs" | "d1" | "other" | ""
```

## Math (`rate_week`)

`app/ratings/engines.py` must expose:

```python
def rate_week(games: list[dict], *, sport: str) -> dict[str, dict]:
    """school -> {srs, elo, elo_peak, massey, colley, sos, sor, wins, losses}

    Process games in (week, home, away) order. Elo is sequential.
    The other systems use the whole list at once.
    """
```

**SRS.** One least-squares row per game: `+1` at home, `-1` at away. No home-field term. Use `numpy.linalg.lstsq`.

Football uses the published Sports-Reference rule so the number can be compared with their ratings. A win counts as at least 7 points and at most 24 (a loss is −7 to −24). Every non-FBS opponent is one shared team. The zero point is the mean of the FBS teams, not that shared team. A 10–0 game between two FBS teams is still SRS `+5` / `−5`.

Basketball uses the raw margin. Games against a non-D1 opponent are left out. The zero point is the mean of the Division I teams.

**SOS.** Mean of opponents’ SRS, one entry per counted game.

**Elo.** `K = 32`. Expected score `1 / (1 + 10 ** ((rating_b - rating_a) / 400))`. Add home field to the home team’s rating before the expected score: **+55** football, **+30** basketball. Update both teams. `elo` is the final rating. `elo_peak` is the max rating that team reached after any game.

Football multiplies that update by the published FiveThirtyEight margin factor: `ln(|margin| + 1) * 2.2 / (winner Elo diff * 0.001 + 2.2)`. The winner’s Elo diff includes home field, and the denominator is not allowed below 0.5. A tie keeps the factor at 1. Basketball stays win/loss only. Every team still starts at 1500 or 1200. There is no preseason prior, so the number will not match a site that carries last year’s rating.

**Massey.** Off-diagonal `M_ij = -(games between i and j)`. Diagonal = games played. `b_i` = sum of margins from i’s perspective (win by 7 is +7). Replace the last row with ones and set that `b` entry to 0. Solve the square system with `numpy.linalg.lstsq`.

**Colley.** Diagonal `2 + games played`. Off-diagonal `-(games between)`. `b = 1 + 0.5 * (wins - losses)`. Solve `Cx = b`. Do not replace a row. Ratings for a two-team league fall between 0 and 1.

**SOR.** Let `R25` be the mean SRS of the 25 highest-SRS teams (or all teams if fewer than 25). For each of this team’s games, expected margin versus that opponent is `R25 - opponent_srs`. Win probability is `1 / (1 + exp(-expected_margin / scale))` with scale **14** (football) or **11** (basketball). Stored SOR is the Poisson-binomial probability that those independent games produce **at least as many wins** as this team actually has. Value is 0 to 1. The ratings page and `/api/sports/ratings` show one minus that probability, so a higher number is a more impressive record.

**CFP column.** Football pages add the current Playoff Committee rank from the same ESPN poll as `/sports/cfb/top25?poll=cfp`. It is not recomputed for an earlier week. A team outside the top 25 has no rank. The column is omitted when that poll cannot be loaded.

### Required closed forms (put these in `tests/test_ratings_math.py`)

One game, home 10 away 0, both fbs:

- SRS home `5`, away `-5` (tol `1e-6`)
- Massey home `5`, away `-5`
- Colley home `0.625`, away `0.375`
- Wins/losses `1-0` and `0-1`
- A second game marked `is_forfeit` does not change those numbers
- Elo: home ends above 1500, away below 1500, and home’s peak equals home’s final rating

Mean SRS across the teams in any fixture is about 0.

## Storage (`app/ratings/db.py`)

SQLite file: `RATINGS_DB_PATH`, else `{CACHE_DIR or ./data}/ratings.db`. Same connection style as `app/fantasy/db.py` (WAL, `Row`, mkdir).

Tables: `teams`, `raw_games`, `games`, `ratings`, `player_impact`, `pipeline_log`.

- `teams`: school, conference, classification, sport, logo_url. Unique `(sport, school)`.
- `raw_games`: sport, source_id, payload JSON, fetched_at. Unique `(sport, source_id)`. Insert or replace the payload.
- `games`: sport, season, week, start_date, home_team, away_team, home_points, away_points, overtime_periods, is_conference, venue, is_forfeit, source_id. Unique `(sport, source_id)`.
- `ratings`: team_id, sport, season, week, srs, elo, elo_peak, massey, colley, sos, sor, wins, losses, computed_at. Unique `(team_id, sport, season, week)`. Replace that week on rerun. Do not delete other weeks.
- `player_impact`: team_id, sport, season, week, player_name, position, epa_contribution_pct, is_out default 0. Create it. Leave it empty.
- `pipeline_log`: started_at, finished_at, sport, season, status, message.

Public functions:

```python
def init_db(conn=None) -> None: ...
def upsert_raw(sport, source_id, payload: dict) -> None: ...
def upsert_game(game: dict) -> None: ...
def upsert_team(team: dict) -> None: ...
def replace_week_ratings(sport: str, season: int, week: int, rows: list[dict]) -> None: ...
def list_board(sport: str, season: int | None, week: int | None) -> dict: ...
def log_run(**fields) -> None: ...
```

`list_board` returns:

```python
{
  "available": bool,          # True only when at least one rating row exists
  "sport": "football",
  "season": 2026,             # latest season if None was passed
  "week": 14,                 # latest week in that season if None
  "seasons": [2026, 2025],    # descending
  "weeks": [1, 2, 14],
  "notice": "",               # short plain sentence when empty
  "rows": [
     {
       "school": "Utah", "conference": "Big 12", "logo": "https://...",
       "wins": 10, "losses": 2,
       "srs": 21.4, "elo": 1710.2, "elo_peak": 1740.0,
       "massey": 20.1, "colley": 0.82, "sos": 4.2, "sor": 0.71,
       "spark": [18.1, 19.0, 21.4],  # that season's SRS by week, ascending
     }
  ],
}
```

Rows are rated teams only, sorted by SRS descending. `spark` can be a short list.

## Fetch (`app/ratings/api_client.py`)

Env `CFBD_API_KEY`. Header `Authorization: Bearer <key>`.

- Football games: `GET https://api.collegefootballdata.com/games?year={season}` for `seasonType=regular` and `postseason`. Also `GET /teams?year={season}`.
- Basketball games: `GET https://api.collegebasketballdata.com/games?season={season}`. Teams: `GET https://api.collegebasketballdata.com/teams`.

Timeout 30s. Raise `RatingsApiError` with the status code on HTTP failure. If the key is missing, `fetch_games` / `fetch_teams` use the public ESPN scoreboard (`app/ratings/espn.py`) instead of calling CollegeFootballData. Football is FBS group 80 by week. Basketball is men's Division I group 50 by day. Standings mark FBS / D1; other opponents stay in the matrix and off the page.

Normalize to the game dict above plus `source_id` (string), `season`, `start_date`, `overtime_periods`, `is_conference`, `venue`, `is_forfeit`. Keep the raw object for `raw_games`. Unknown score fields mean the game is not final: still store raw, skip `games` until points exist.

## Pipeline (`app/ratings/pipeline.py` and `scripts/ratings-refresh.py`)

```python
def refresh(sport: str, season: int) -> dict:
    """Fetch, store raw, upsert completed games, recompute every week that has games.
    Football weeks use the API week (null week -> 0).
    Basketball with no week uses week 0 only.
    Writes pipeline_log. Returns {status, games, weeks}.
    """
```

`python scripts/ratings-refresh.py` refreshes football and basketball for the current season (`season_for`: football uses the calendar year from August on, otherwise the previous year; basketball uses the ending year, so November and December belong to next year). No CollegeFootballData key: the same script fills the database from ESPN and logs `ESPN public scoreboard`.

## Tests

Use `/home/tony/work/news/.venv/bin/python -m pytest` on your new test file only. Point `RATINGS_DB_PATH` at a temp file. No network.