"""Refresh season data and publish cumulative weekly ratings."""

from datetime import date
from itertools import groupby

from . import api_client, db


def season_for(sport: str, today: date | None = None) -> int:
    """Football uses the fall calendar year. Basketball uses the season's ending year."""
    today = today or date.today()
    if sport == "basketball":
        return today.year + 1 if today.month >= 11 else today.year
    return today.year if today.month >= 8 else today.year - 1


def rate_week(games: list[dict], *, sport: str) -> dict[str, dict]:
    from .engines import rate_week as compute_ratings

    return compute_ratings(games, sport=sport)


def _store_and_rate(sport: str, season: int, raw_teams: list[dict], raw_games: list[dict]) -> tuple[int, int]:
    scope = (sport, season)
    with db.transaction() as conn:
        conn.execute("BEGIN IMMEDIATE")
        previous_weeks = {row[0] for row in conn.execute(
            "SELECT DISTINCT week FROM games WHERE sport = ? AND season = ? AND is_forfeit = 0", scope
        )}
        for raw in raw_teams:
            team = api_client.normalize_team(raw, sport)
            if team["school"]:
                db.upsert_team(team, conn=conn)

        for raw in raw_games:
            game = api_client.normalize_game(raw, sport, season)
            db.upsert_raw(sport, game["source_id"], raw, conn=conn)
            if game["home_points"] is None or game["away_points"] is None:
                conn.execute(
                    "DELETE FROM games WHERE sport = ? AND source_id = ?", (sport, game["source_id"])
                )
                continue
            for side in ("home", "away"):
                school = game[side]
                if not school:
                    raise api_client.RatingsApiError(f"Game {game['source_id']} is missing its {side} team")
                db.upsert_team({
                    "sport": sport,
                    "school": school,
                    "classification": game[f"{side}_division"],
                    "conference": raw.get(f"{side}Conference"),
                }, conn=conn)
            db.upsert_game(game, conn=conn)

        games = [dict(row) for row in conn.execute(
            """SELECT g.week, g.home_team AS home, g.away_team AS away, g.home_points, g.away_points,
                      COALESCE(h.classification, '') AS home_division,
                      COALESCE(a.classification, '') AS away_division
               FROM games g
               JOIN teams h ON h.sport = g.sport AND h.school = g.home_team
               JOIN teams a ON a.sport = g.sport AND a.school = g.away_team
               WHERE g.sport = ? AND g.season = ? AND g.is_forfeit = 0
               ORDER BY g.week, g.home_team, g.away_team, g.start_date, g.source_id""",
            scope,
        )]
        team_ids = {row["school"]: row["id"] for row in conn.execute(
            "SELECT school, id FROM teams WHERE sport = ?", (sport,)
        )}
        cumulative = []
        weeks = set()
        for week, week_games in groupby(games, key=lambda game: game["week"]):
            cumulative.extend(week_games)
            ratings = rate_week(cumulative, sport=sport)
            rows = [{"team_id": team_ids[school], **rating} for school, rating in ratings.items()]
            db.replace_week_ratings(sport, season, week, rows, conn=conn)
            weeks.add(week)
        for week in previous_weeks - weeks:
            db.replace_week_ratings(sport, season, week, [], conn=conn)
    return len(games), len(weeks)


def refresh(sport: str, season: int) -> dict:
    """Fetch a season, recompute its weekly snapshots, and record the outcome."""
    started_at = db.utc_now()
    status, message = "ok", ""
    games, weeks = 0, 0
    try:
        raw_games = api_client.fetch_games(sport, season)
        raw_teams = api_client.fetch_teams(sport, season)
        games, weeks = _store_and_rate(sport, season, raw_teams, raw_games)
    except Exception as exc:
        message = str(exc)
        status = "error"
        if isinstance(exc, api_client.RatingsApiError) and message == api_client.MISSING_KEY:
            status = "skipped"
    if status == "ok" and not api_client._key():
        message = "ESPN public scoreboard"

    db.log_run(
        started_at=started_at, finished_at=db.utc_now(), sport=sport, season=season,
        status=status, message=message,
    )
    return {"status": status, "games": games, "weeks": weeks}
