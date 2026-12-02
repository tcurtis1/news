"""Ratings pages on the existing Sports section."""

from __future__ import annotations

import os

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app.sports import LEAGUES, has_standings, league_news_query

router = APIRouter(tags=["ratings"])

PUBLIC_BASE = os.environ.get("PUBLIC_BASE", "https://news.yoyosup.com").rstrip("/")
LEAGUE_SPORT = {"cfb": "football", "mcbb": "basketball"}


def spark_points(values, width: float = 72, height: float = 16) -> str:
    nums = [float(value) for value in values or [] if isinstance(value, (int, float))]
    if len(nums) < 2:
        return ""
    low, high = min(nums), max(nums)
    span = high - low or 1.0
    points = []
    last = len(nums) - 1
    for index, value in enumerate(nums):
        x = 0 if last == 0 else index * width / last
        y = height - 1 - ((value - low) / span) * (height - 2)
        points.append(f"{x:.1f},{y:.1f}")
    return " ".join(points)


def _leagues() -> list[dict]:
    return [{"slug": slug, **meta} for slug, meta in LEAGUES.items()]


def _board(league: str, season: int | None, week: int | None, beta: int | None = None) -> dict:
    from app.ratings.service import list_board, list_player_impact

    sport = LEAGUE_SPORT[league]
    board = list_board(sport, season, week)
    board["beta"] = False
    board["outs"] = []

    if beta == 1 and board.get("available") and board["season"] is not None and board["week"] is not None:
        from app.ratings.impact import apply_penalty

        board["beta"] = True
        outs = list_player_impact(sport, board["season"], board["week"])
        board["outs"] = outs

        penalties: dict[str, float] = {}
        for entry in outs:
            if entry["is_out"]:
                penalties[entry["school"]] = penalties.get(entry["school"], 0) + entry["epa_contribution_pct"]
        for school in penalties:
            penalties[school] = min(penalties[school] / 100, 0.40)

        adjusted = []
        for row in board["rows"]:
            pen = penalties.get(row["school"], 0)
            if pen > 0:
                adj = apply_penalty(row, pen)
                adj["_unadjusted"] = {
                    "srs": row["srs"],
                    "elo": row["elo"],
                    "elo_peak": row["elo_peak"],
                    "massey": row["massey"],
                    "colley": row["colley"],
                }
                adjusted.append(adj)
            else:
                adjusted.append(row)
        board["rows"] = adjusted

    for row in board.get("rows") or []:
        row["spark_points"] = spark_points(row.get("spark"))

    if not board.get("notice") and not board.get("available"):
        board["notice"] = "Ratings are not ready yet. They appear after the first refresh."
    return board


@router.get("/sports/{league}/ratings", response_class=HTMLResponse)
async def sports_strength(request: Request, league: str, season: int | None = None, week: int | None = None, beta: int | None = None):
    if league not in LEAGUE_SPORT:
        raise HTTPException(status_code=404, detail="League not found")
    meta = LEAGUES[league]
    board = _board(league, season, week, beta)
    response = request.app.state.templates.TemplateResponse(
        request,
        "sports_strength.html",
        {
            "public_base": PUBLIC_BASE,
            "page_title": f"{meta['short_name']} ratings",
            "meta_description": f"Yoyosup strength ratings for {meta['name']}: SRS, Elo, Massey, Colley, schedule, and record.",
            "heading": meta["name"],
            "leagues": _leagues(),
            "active_league": league,
            "has_rankings": True,
            "rankings_view": "ratings",
            "has_standings": has_standings(league),
            "news_query": league_news_query(league),
            "strength": board,
        },
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/api/sports/ratings")
async def api_sports_ratings(league: str, season: int | None = None, week: int | None = None, beta: int | None = None):
    if league not in LEAGUE_SPORT:
        raise HTTPException(status_code=404, detail="League not found")
    return JSONResponse(_board(league, season, week, beta))


@router.post("/sports/{league}/ratings/impact")
async def post_player_impact(
    request: Request,
    league: str,
    season: int = Form(...),
    week: int = Form(...),
    school: str = Form(...),
    player_name: str = Form(...),
    position: str = Form(""),
    epa_pct: float = Form(...),
    is_out: int = Form(1),
):
    if league not in LEAGUE_SPORT:
        raise HTTPException(status_code=404, detail="League not found")

    from app.ratings.service import upsert_player_impact

    sport = LEAGUE_SPORT[league]
    try:
        upsert_player_impact(sport, school, season, week, player_name, position, epa_pct, is_out)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    params = f"?season={season}&week={week}&beta=1"
    return RedirectResponse(f"/sports/{league}/ratings{params}", status_code=303)
