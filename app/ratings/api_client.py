"""Fetch and normalize the college ratings feeds."""

import os

import httpx

BASE_URLS = {
    "football": "https://api.collegefootballdata.com",
    "basketball": "https://api.collegebasketballdata.com",
}
MISSING_KEY = "CFBD_API_KEY is not set"
_espn_teams: dict[tuple[str, int], list[dict]] = {}


class RatingsApiError(RuntimeError):
    pass


def _key() -> str:
    return os.environ.get("CFBD_API_KEY", "").strip()


def _get(sport: str, path: str, **params) -> list[dict]:
    key = _key()
    if not key:
        raise RatingsApiError(MISSING_KEY)
    url = BASE_URLS[sport] + path
    try:
        response = httpx.get(url, params=params, headers={"Authorization": f"Bearer {key}"}, timeout=30)
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise RatingsApiError(f"{sport} {path} returned HTTP {exc.response.status_code}") from exc
    except httpx.RequestError as exc:
        raise RatingsApiError(f"{sport} {path} request failed: {exc}") from exc
    try:
        payload = response.json()
    except ValueError as exc:
        raise RatingsApiError(f"{sport} {path} returned invalid JSON") from exc
    if not isinstance(payload, list) or any(not isinstance(item, dict) for item in payload):
        raise RatingsApiError(f"{sport} {path} returned an unexpected response")
    return payload


def fetch_games(sport: str, season: int) -> list[dict]:
    if not _key():
        from . import espn

        games, teams = espn.load(sport, season)
        _espn_teams[(sport, season)] = teams
        return games
    if sport == "football":
        return _get(sport, "/games", year=season, seasonType="regular") + _get(
            sport, "/games", year=season, seasonType="postseason"
        )
    return _get(sport, "/games", season=season)


def fetch_teams(sport: str, season: int) -> list[dict]:
    if not _key():
        teams = _espn_teams.pop((sport, season), None)
        if teams is None:
            from . import espn

            _, teams = espn.load(sport, season)
        return teams
    params = {"year": season} if sport == "football" else {}
    return _get(sport, "/teams", **params)


def normalize_division(value: str | None) -> str:
    label = (value or "").strip().lower()
    if label in {"d1", "division i", "division 1", "di", "ncaa division i"}:
        return "d1"
    return label if label in {"fbs", "fcs", ""} else "other"


def normalize_team(raw: dict, sport: str) -> dict:
    logos = raw.get("logos") or []
    return {
        "sport": sport,
        "school": _first(raw, "school", "team", "name"),
        "conference": _first(raw, "conference"),
        "classification": normalize_division(_first(raw, "classification", "division")),
        "logo_url": _first(raw, "logo", "logoUrl", "logo_url") or next(iter(logos), None),
    }


def _first(raw: dict, *keys):
    for key in keys:
        if key in raw and raw[key] is not None:
            return raw[key]
    return None


def normalize_game(raw: dict, sport: str, season: int) -> dict:
    source_id = _first(raw, "id", "gameId", "game_id")
    if source_id is None:
        raise RatingsApiError(f"{sport} game is missing its source ID")
    return {
        "sport": sport,
        "source_id": str(source_id),
        "season": season,
        "week": _first(raw, "week"),
        "start_date": _first(raw, "startDate", "start_date"),
        "home": _first(raw, "homeTeam", "home_team"),
        "away": _first(raw, "awayTeam", "away_team"),
        "home_division": normalize_division(_first(raw, "homeClassification", "homeDivision", "home_classification")),
        "away_division": normalize_division(_first(raw, "awayClassification", "awayDivision", "away_classification")),
        "home_points": _first(raw, "homePoints", "home_points", "homeScore"),
        "away_points": _first(raw, "awayPoints", "away_points", "awayScore"),
        "overtime_periods": _first(raw, "overtimePeriods", "overtime_periods") or 0,
        "is_conference": bool(_first(raw, "conferenceGame", "conference_game", "isConferenceGame")),
        "venue": _first(raw, "venue", "venueName", "venue_name"),
        "is_forfeit": bool(_first(raw, "isForfeit", "is_forfeit", "forfeit")),
    }
