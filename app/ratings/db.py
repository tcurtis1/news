"""SQLite storage for college ratings and refresh history."""

from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3


_SCHEMA = """
CREATE TABLE IF NOT EXISTS teams (
    id INTEGER PRIMARY KEY,
    school TEXT NOT NULL,
    conference TEXT,
    classification TEXT,
    sport TEXT NOT NULL,
    logo_url TEXT,
    UNIQUE (sport, school)
);
CREATE TABLE IF NOT EXISTS raw_games (
    sport TEXT NOT NULL,
    source_id TEXT NOT NULL,
    payload TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    UNIQUE (sport, source_id)
);
CREATE TABLE IF NOT EXISTS games (
    sport TEXT NOT NULL,
    season INTEGER NOT NULL,
    week INTEGER NOT NULL,
    start_date TEXT,
    home_team TEXT NOT NULL,
    away_team TEXT NOT NULL,
    home_points INTEGER NOT NULL,
    away_points INTEGER NOT NULL,
    overtime_periods INTEGER,
    is_conference INTEGER NOT NULL DEFAULT 0,
    venue TEXT,
    is_forfeit INTEGER NOT NULL DEFAULT 0,
    source_id TEXT NOT NULL,
    UNIQUE (sport, source_id)
);
CREATE INDEX IF NOT EXISTS games_season_week ON games (sport, season, week);
CREATE TABLE IF NOT EXISTS ratings (
    team_id INTEGER NOT NULL REFERENCES teams(id),
    sport TEXT NOT NULL,
    season INTEGER NOT NULL,
    week INTEGER NOT NULL,
    srs REAL NOT NULL,
    elo REAL NOT NULL,
    elo_peak REAL NOT NULL,
    massey REAL NOT NULL,
    colley REAL NOT NULL,
    sos REAL NOT NULL,
    sor REAL NOT NULL,
    wins INTEGER NOT NULL,
    losses INTEGER NOT NULL,
    computed_at TEXT NOT NULL,
    UNIQUE (team_id, sport, season, week)
);
CREATE INDEX IF NOT EXISTS ratings_season_week ON ratings (sport, season, week);
CREATE TABLE IF NOT EXISTS player_impact (
    team_id INTEGER NOT NULL REFERENCES teams(id),
    sport TEXT NOT NULL,
    season INTEGER NOT NULL,
    week INTEGER NOT NULL,
    player_name TEXT NOT NULL,
    position TEXT,
    epa_contribution_pct REAL,
    is_out INTEGER NOT NULL DEFAULT 0,
    UNIQUE (team_id, sport, season, week, player_name)
);
CREATE TABLE IF NOT EXISTS pipeline_log (
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    sport TEXT NOT NULL,
    season INTEGER NOT NULL,
    status TEXT NOT NULL,
    message TEXT
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_connection() -> sqlite3.Connection:
    path = Path(os.environ.get("RATINGS_DB_PATH") or Path(os.environ.get("CACHE_DIR") or "./data") / "ratings.db")
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn=None) -> None:
    if conn is not None:
        conn.executescript(_SCHEMA)
        return
    with closing(get_connection()) as conn:
        init_db(conn)


@contextmanager
def transaction(conn=None):
    if conn is not None:
        yield conn
        return
    with closing(get_connection()) as conn:
        init_db(conn)
        with conn:
            yield conn


def upsert_raw(sport, source_id, payload: dict, *, conn=None) -> None:
    with transaction(conn) as conn:
        conn.execute(
            """INSERT OR REPLACE INTO raw_games (sport, source_id, payload, fetched_at)
               VALUES (?, ?, ?, ?)""",
            (sport, source_id, json.dumps(payload), utc_now()),
        )


def upsert_game(game: dict, *, conn=None) -> None:
    with transaction(conn) as conn:
        conn.execute(
            """INSERT OR REPLACE INTO games (
                   sport, season, week, start_date, home_team, away_team, home_points, away_points,
                   overtime_periods, is_conference, venue, is_forfeit, source_id
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                game["sport"], game["season"], game.get("week") or 0, game.get("start_date"),
                game.get("home_team") or game["home"], game.get("away_team") or game["away"],
                game["home_points"], game["away_points"], game.get("overtime_periods", 0),
                bool(game.get("is_conference")), game.get("venue"), bool(game.get("is_forfeit")),
                game["source_id"],
            ),
        )


def upsert_team(team: dict, *, conn=None) -> None:
    with transaction(conn) as conn:
        conn.execute(
            """INSERT INTO teams (sport, school, conference, classification, logo_url)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT (sport, school) DO UPDATE SET
                   conference = COALESCE(excluded.conference, teams.conference),
                   classification = COALESCE(NULLIF(excluded.classification, ''), teams.classification),
                   logo_url = COALESCE(excluded.logo_url, teams.logo_url)""",
            (team["sport"], team["school"], team.get("conference"), team.get("classification"), team.get("logo_url")),
        )


def replace_week_ratings(sport: str, season: int, week: int, rows: list[dict], *, conn=None) -> None:
    with transaction(conn) as conn:
        conn.execute("DELETE FROM ratings WHERE sport = ? AND season = ? AND week = ?", (sport, season, week))
        computed_at = utc_now()
        conn.executemany(
            """INSERT INTO ratings (
                   team_id, sport, season, week, srs, elo, elo_peak, massey, colley, sos, sor, wins, losses, computed_at
               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (row["team_id"], sport, season, week, row["srs"], row["elo"], row["elo_peak"],
                 row["massey"], row["colley"], row["sos"], row["sor"], row["wins"], row["losses"], computed_at)
                for row in rows
            ],
        )


def log_run(**fields) -> None:
    with transaction() as conn:
        conn.execute(
            """INSERT INTO pipeline_log (started_at, finished_at, sport, season, status, message)
               VALUES (:started_at, :finished_at, :sport, :season, :status, :message)""",
            {"message": None, **fields},
        )


def upsert_player_impact(sport, school, season, week, player_name, position, epa_contribution_pct, is_out) -> None:
    name = (player_name or "").strip()
    if not name or len(name) > 80:
        raise ValueError("player_name must be 1-80 characters")
    if not (0 <= epa_contribution_pct <= 40):
        raise ValueError("epa_contribution_pct must be 0-40")
    with transaction() as conn:
        row = conn.execute(
            "SELECT id FROM teams WHERE sport = ? AND school = ?",
            (sport, school),
        ).fetchone()
        if row is None:
            raise ValueError(f"Unknown school: {school}")
        team_id = row["id"]
        conn.execute(
            """INSERT INTO player_impact (team_id, sport, season, week, player_name, position, epa_contribution_pct, is_out)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (team_id, sport, season, week, player_name) DO UPDATE SET
                   position = excluded.position,
                   epa_contribution_pct = excluded.epa_contribution_pct,
                   is_out = excluded.is_out""",
            (team_id, sport, season, week, name, position, epa_contribution_pct, int(bool(is_out))),
        )


def list_player_impact(sport, season, week) -> list[dict]:
    with transaction() as conn:
        rows = conn.execute(
            """SELECT t.school, pi.player_name, pi.position, pi.epa_contribution_pct, pi.is_out
               FROM player_impact pi
               JOIN teams t ON t.id = pi.team_id
               WHERE pi.sport = ? AND pi.season = ? AND pi.week = ?
               ORDER BY t.school, pi.player_name""",
            (sport, season, week),
        ).fetchall()
        return [dict(r) for r in rows]


def list_board(sport: str, season: int | None = None, week: int | None = None) -> dict:
    with transaction() as conn:
        conn.execute("BEGIN")
        seasons = [row[0] for row in conn.execute(
            "SELECT DISTINCT season FROM ratings WHERE sport = ? ORDER BY season DESC", (sport,)
        )]
        if season is None and seasons:
            season = seasons[0]
        weeks = [row[0] for row in conn.execute(
            "SELECT DISTINCT week FROM ratings WHERE sport = ? AND season = ? ORDER BY week", (sport, season)
        )]
        if week is None and weeks:
            week = weeks[-1]
        rows = []
        division = {"football": "fbs", "basketball": "d1"}[sport]
        history = {}
        for rating in conn.execute(
            """SELECT team_id, srs FROM ratings
               WHERE sport = ? AND season = ? ORDER BY week""",
            (sport, season),
        ):
            history.setdefault(rating["team_id"], []).append(rating["srs"])
        for rating in conn.execute(
            """SELECT t.school, t.conference, t.logo_url AS logo, r.team_id, r.wins, r.losses,
                      r.srs, r.elo, r.elo_peak, r.massey, r.colley, r.sos, r.sor
               FROM ratings r JOIN teams t ON t.id = r.team_id
               WHERE r.sport = ? AND r.season = ? AND r.week = ?
                 AND COALESCE(LOWER(TRIM(t.classification)), '') IN ('', ?)
               ORDER BY r.srs DESC, t.school""",
            (sport, season, week, division),
        ):
            row = dict(rating)
            row["spark"] = history[row.pop("team_id")]
            rows.append(row)
    return {
        "available": bool(rows),
        "sport": sport,
        "season": season,
        "week": week,
        "seasons": seasons,
        "weeks": weeks,
        "notice": "" if rows else "No ratings are available for this selection.",
        "rows": rows,
    }
