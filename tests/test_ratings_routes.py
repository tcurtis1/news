"""Ratings menu renders on college sports pages."""

import pytest
from fastapi.testclient import TestClient

import app.main as main_mod
from app.ratings import service


class _Poll:
    def __init__(self, data):
        self.data = data


async def _no_committee(*_args, **_kwargs):
    return _Poll({"available": False, "teams": []})


@pytest.fixture(autouse=True)
def isolated_analytics(monkeypatch, tmp_path):
    import app.analytics as analytics_mod

    monkeypatch.setattr(analytics_mod, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(analytics_mod, "STORE_PATH", tmp_path / "analytics.json")
    monkeypatch.setattr("app.ratings.routes.get_rankings", _no_committee)


def _board():
    return {
        "available": True,
        "sport": "football",
        "season": 2026,
        "week": 1,
        "seasons": [2026],
        "weeks": [1],
        "notice": "",
        "rows": [
            {
                "school": "Utah",
                "conference": "Big 12",
                "logo": "https://example.test/utah.png",
                "wins": 1,
                "losses": 0,
                "srs": 5.0,
                "elo": 1520.4,
                "elo_peak": 1520.4,
                "massey": 5.0,
                "colley": 0.625,
                "sos": -5.0,
                "sor": 0.2,
                "spark": [4.0, 5.0],
            }
        ],
    }


def test_cfb_ratings_page_shows_table_logo_and_nav(monkeypatch):
    monkeypatch.setattr(service, "list_board", lambda sport, season, week: _board())
    response = TestClient(main_mod.app).get("/sports/cfb/ratings")
    assert response.status_code == 200
    html = response.text
    assert 'href="/sports/cfb/ratings"' in html
    assert "Team strength" in html
    assert 'title="Utah"' in html
    assert "https://example.test/utah.png" in html
    assert "5.0" in html
    assert "0.625" in html
    assert "0.800" in html
    assert "Player Impact (beta)" in html
    assert 'class="strength-sparkline"' in html
    assert 'id="strength-find"' in html
    assert "higher number is a more impressive record" in html
    assert 'data-sort-key="cfp"' not in html


def test_empty_ratings_explain_themselves(monkeypatch):
    monkeypatch.setattr(
        service,
        "list_board",
        lambda sport, season, week: {
            "available": False,
            "sport": "basketball",
            "season": None,
            "week": None,
            "seasons": [],
            "weeks": [],
            "notice": "Ratings are not ready yet. They appear after the first refresh.",
            "rows": [],
        },
    )
    response = TestClient(main_mod.app).get("/sports/mcbb/ratings")
    assert response.status_code == 200
    assert "Ratings are not ready yet" in response.text
    assert "strength-table" not in response.text


def test_other_leagues_have_no_ratings_page():
    response = TestClient(main_mod.app).get("/sports/nfl/ratings")
    assert response.status_code == 404


def test_api_returns_the_board(monkeypatch):
    monkeypatch.setattr(service, "list_board", lambda sport, season, week: _board())
    response = TestClient(main_mod.app).get("/api/sports/ratings?league=cfb")
    assert response.status_code == 200
    body = response.json()
    assert body["rows"][0]["school"] == "Utah"
    assert body["rows"][0]["sor"] == 0.8
    assert body["rows"][0]["cfp"] is None
    assert body["committee"]["available"] is False


def test_cfb_page_shows_committee_rank_and_leaves_others_blank(monkeypatch):
    monkeypatch.setattr(service, "list_board", lambda sport, season, week: _board())

    async def poll(*_args, **_kwargs):
        return _Poll({
            "available": True,
            "poll_name": "Playoff Committee Rankings",
            "week_label": "Week 14",
            "teams": [
                {"name": "Georgia", "current": 1},
                {"name": "Utah", "current": 2},
                {"name": "Southern California", "current": 12},
            ],
        })

    monkeypatch.setattr("app.ratings.routes.get_rankings", poll)
    response = TestClient(main_mod.app).get("/sports/cfb/ratings")
    assert response.status_code == 200
    html = response.text
    assert 'data-sort-key="cfp"' in html
    assert 'data-cfp="2"' in html
    assert "Week 14" in html
    assert "Playoff Committee rank" in html

    api = TestClient(main_mod.app).get("/api/sports/ratings?league=cfb")
    row = api.json()["rows"][0]
    assert row["cfp"] == 2
    assert row["sor"] == 0.8


def test_committee_poll_failure_still_renders(monkeypatch):
    monkeypatch.setattr(service, "list_board", lambda sport, season, week: _board())

    async def broken(*_args, **_kwargs):
        raise RuntimeError("espn down")

    monkeypatch.setattr("app.ratings.routes.get_rankings", broken)
    response = TestClient(main_mod.app).get("/sports/cfb/ratings")
    assert response.status_code == 200
    assert "Utah" in response.text
    assert 'data-sort-key="cfp"' not in response.text
