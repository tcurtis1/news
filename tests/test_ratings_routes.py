"""Ratings menu renders on college sports pages."""

import pytest
from fastapi.testclient import TestClient

import app.main as main_mod
from app.ratings import service


@pytest.fixture(autouse=True)
def isolated_analytics(monkeypatch, tmp_path):
    import app.analytics as analytics_mod

    monkeypatch.setattr(analytics_mod, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(analytics_mod, "STORE_PATH", tmp_path / "analytics.json")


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
                "sor": 0.5,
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
    assert "Player Impact (beta)" in html
    assert 'class="strength-sparkline"' in html
    assert 'id="strength-find"' in html
    assert "not the AP poll" in html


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
    assert response.json()["rows"][0]["school"] == "Utah"
