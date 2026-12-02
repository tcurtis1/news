"""Public ESPN scoreboard used when CFBD_API_KEY is not set.

Football is the FBS slate (group 80), one request per week. Basketball is the
Division I slate (group 50), one request per day from November 1 through today
or April 30. Standings decide who is FBS or D1. Everyone else stays in the
matrix as FCS or other and is hidden on the page.
"""

from datetime import date, timedelta

from . import api_client

FOOTBALL_BOARD = "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard"
BASKETBALL_BOARD = "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard"
FOOTBALL_STANDINGS = "https://site.api.espn.com/apis/v2/sports/football/college-football/standings"
BASKETBALL_STANDINGS = "https://site.api.espn.com/apis/v2/sports/basketball/mens-college-basketball/standings"
HEADERS = {"User-Agent": "yoyonews-ratings/1", "Accept": "application/json"}
PAGE_LIMIT = 300


def load(sport: str, season: int) -> tuple[list[dict], list[dict]]:
    index = _standings_index(_get(FOOTBALL_STANDINGS if sport == "football" else BASKETBALL_STANDINGS, {"season": season}), sport)
    if sport == "football":
        events, regular_weeks = _football_events(season)
    else:
        events = _basketball_events(season)
        regular_weeks = 0
    games = []
    seen = set()
    for event in events:
        game = event_to_game(event, sport, index, regular_weeks)
        if game is None or game["id"] in seen:
            continue
        seen.add(game["id"])
        games.append(game)
    return games, list(index.values())


def event_to_game(event: dict, sport: str, index: dict, regular_weeks: int) -> dict | None:
    comp = (event.get("competitions") or [None])[0]
    if not isinstance(comp, dict):
        return None
    home = away = None
    for competitor in comp.get("competitors") or []:
        if competitor.get("homeAway") == "home":
            home = competitor
        elif competitor.get("homeAway") == "away":
            away = competitor
    if not home or not away or not event.get("id"):
        return None
    status = str(((comp.get("status") or {}).get("type") or {}).get("name") or "")
    final = status == "STATUS_FINAL"
    home_side = _side(home, sport, index, final)
    away_side = _side(away, sport, index, final)
    week = _football_week(event, regular_weeks) if sport == "football" else None
    return {
        "id": str(event["id"]),
        "week": week,
        "startDate": event.get("date"),
        "homeTeam": home_side["school"],
        "awayTeam": away_side["school"],
        "homeClassification": home_side["classification"],
        "awayClassification": away_side["classification"],
        "homePoints": home_side["points"],
        "awayPoints": away_side["points"],
        "homeConference": home_side["conference"],
        "awayConference": away_side["conference"],
        "overtimePeriods": _overtime(sport, home, away) if final else 0,
        "conferenceGame": bool(comp.get("conferenceCompetition")),
        "venue": (comp.get("venue") or {}).get("fullName"),
        "isForfeit": "FORFEIT" in status,
    }


def _side(competitor: dict, sport: str, index: dict, final: bool) -> dict:
    team = competitor.get("team") or {}
    meta = index.get(str(team.get("id") or ""))
    points = None
    if final and competitor.get("score") not in (None, ""):
        points = int(float(competitor["score"]))
    if meta:
        return {**meta, "points": points}
    return {
        "school": _school_label(team),
        "conference": None,
        "classification": "fcs" if sport == "football" else "other",
        "logo": team.get("logo"),
        "points": points,
    }


def _school_label(team: dict) -> str:
    return str(team.get("location") or team.get("shortDisplayName") or team.get("displayName") or "").strip()


def _football_week(event: dict, regular_weeks: int) -> int | None:
    raw = event.get("week")
    number = raw.get("number") if isinstance(raw, dict) else raw
    if number is None:
        return None
    week = int(number)
    season_type = (event.get("season") or {}).get("type")
    if season_type == 3 and regular_weeks:
        return week + regular_weeks
    return week


def _overtime(sport: str, home: dict, away: dict) -> int:
    regulation = 4 if sport == "football" else 2
    played = max(len(home.get("linescores") or []), len(away.get("linescores") or []))
    return max(0, played - regulation)


def _standings_index(payload: dict, sport: str) -> dict:
    classification = "fbs" if sport == "football" else "d1"
    rows = []
    for conference, entry in _walk_standings(payload):
        team = entry.get("team") or {}
        team_id = str(team.get("id") or "")
        if not team_id:
            continue
        logos = team.get("logos") or []
        logo = logos[0].get("href") if logos and isinstance(logos[0], dict) else team.get("logo")
        rows.append({
            "id": team_id,
            "location": str(team.get("location") or "").strip(),
            "short": str(team.get("shortDisplayName") or "").strip(),
            "conference": conference or None,
            "classification": classification,
            "logo": logo,
        })
    locations: dict[str, int] = {}
    for row in rows:
        if row["location"]:
            locations[row["location"]] = locations.get(row["location"], 0) + 1
    index = {}
    for row in rows:
        if row["location"] and locations.get(row["location"]) == 1:
            school = row["location"]
        else:
            school = row["short"] or row["location"]
        if not school or row["id"] in index:
            continue
        index[row["id"]] = {
            "school": school,
            "conference": row["conference"],
            "classification": row["classification"],
            "logo": row["logo"],
        }
    return index


def _walk_standings(node: dict, conference: str | None = None):
    if not isinstance(node, dict):
        return
    name = node.get("name") or node.get("shortName")
    current = name if node.get("isConference") else conference
    entries = (node.get("standings") or {}).get("entries") or []
    for entry in entries:
        yield current or name or "", entry
    for child in node.get("children") or []:
        yield from _walk_standings(child, current)


def _football_events(season: int) -> tuple[list[dict], int]:
    first = _scoreboard(FOOTBALL_BOARD, {"week": 1, "year": season, "seasontype": 2, "groups": 80, "limit": PAGE_LIMIT})
    regular, postseason = _calendar_weeks(first)
    events = list(first.get("events") or [])
    for week in regular:
        if week == 1:
            continue
        events.extend(_scoreboard(FOOTBALL_BOARD, {
            "week": week, "year": season, "seasontype": 2, "groups": 80, "limit": PAGE_LIMIT,
        }).get("events") or [])
    for week in postseason:
        events.extend(_scoreboard(FOOTBALL_BOARD, {
            "week": week, "year": season, "seasontype": 3, "groups": 80, "limit": PAGE_LIMIT,
        }).get("events") or [])
    return events, len(regular)


def _calendar_weeks(payload: dict) -> tuple[list[int], list[int]]:
    regular, postseason = [], []
    leagues = payload.get("leagues") or []
    for block in (leagues[0].get("calendar") if leagues else None) or []:
        numbers = []
        for entry in block.get("entries") or []:
            value = str(entry.get("value") or "")
            if value.isdigit():
                numbers.append(int(value))
        if str(block.get("value")) == "2":
            regular = numbers
        elif str(block.get("value")) == "3":
            postseason = numbers
    return regular or list(range(1, 16)), postseason


def _basketball_events(season: int) -> list[dict]:
    start = date(season - 1, 11, 1)
    end = min(date.today(), date(season, 4, 30))
    events = []
    day = start
    while day <= end:
        payload = _scoreboard(BASKETBALL_BOARD, {"dates": day.strftime("%Y%m%d"), "groups": 50, "limit": PAGE_LIMIT})
        events.extend(payload.get("events") or [])
        day += timedelta(days=1)
    return events


def _scoreboard(url: str, params: dict) -> dict:
    payload = _get(url, params)
    events = payload.get("events") or []
    if len(events) >= PAGE_LIMIT:
        raise api_client.RatingsApiError(f"ESPN scoreboard hit the {PAGE_LIMIT} game cap")
    return payload


def _get(url: str, params: dict) -> dict:
    import time

    last_status = None
    for attempt in range(3):
        try:
            response = api_client.httpx.get(url, params=params, headers=HEADERS, timeout=30)
        except api_client.httpx.RequestError as exc:
            raise api_client.RatingsApiError(f"ESPN request failed: {exc}") from exc
        if response.status_code == 429 and attempt < 2:
            time.sleep(1.5)
            continue
        last_status = response.status_code
        if response.status_code >= 400:
            raise api_client.RatingsApiError(f"ESPN returned HTTP {response.status_code}")
        try:
            payload = response.json()
        except ValueError as exc:
            raise api_client.RatingsApiError("ESPN returned invalid JSON") from exc
        if not isinstance(payload, dict):
            raise api_client.RatingsApiError("ESPN returned an unexpected response")
        return payload
    raise api_client.RatingsApiError(f"ESPN returned HTTP {last_status}")
