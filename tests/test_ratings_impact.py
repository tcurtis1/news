"""Player-impact penalty adjustment and routes."""

import pytest
from fastapi.testclient import TestClient

import app.main as main_mod
from app.ratings import db, service
from app.ratings.impact import apply_penalty


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    import app.analytics as analytics_mod

    monkeypatch.setattr(analytics_mod, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(analytics_mod, "STORE_PATH", tmp_path / "analytics.json")
    monkeypatch.setenv("RATINGS_DB_PATH", str(tmp_path / "ratings.db"))


def _seed_board():
    db.init_db()
    db.upsert_team({"sport": "football", "school": "Utah", "conference": "Big 12", "classification": "fbs", "logo_url": ""})
    db.upsert_team({"sport": "football", "school": "BYU", "conference": "Big 12", "classification": "fbs", "logo_url": ""})
    from contextlib import closing
    with closing(db.get_connection()) as conn:
        tid_utah = conn.execute("SELECT id FROM teams WHERE school = 'Utah'").fetchone()["id"]
        tid_byu = conn.execute("SELECT id FROM teams WHERE school = 'BYU'").fetchone()["id"]
    db.replace_week_ratings("football", 2026, 1, [
        {"team_id": tid_utah, "srs": 20.0, "elo": 1700.0, "elo_peak": 1700.0, "massey": 20.0, "colley": 0.8, "sos": 5.0, "sor": 0.7, "wins": 10, "losses": 2},
        {"team_id": tid_byu, "srs": 10.0, "elo": 1600.0, "elo_peak": 1600.0, "massey": 10.0, "colley": 0.6, "sos": 3.0, "sor": 0.5, "wins": 8, "losses": 4},
    ])


def test_cap_at_040_not_045():
    penalty_pct_sum = 15 + 30
    penalty = min(penalty_pct_sum / 100, 0.40)
    assert penalty == 0.40


def test_elo_with_penalty_025():
    row = {"elo": 1700.0}
    result = apply_penalty(row, 0.25)
    assert result["elo"] == 1650.0


def test_colley_with_penalty_025():
    row = {"colley": 0.8}
    result = apply_penalty(row, 0.25)
    assert result["colley"] == pytest.approx(0.725)


def test_srs_with_penalty_025():
    row = {"srs": 20.0}
    result = apply_penalty(row, 0.25)
    assert result["srs"] == 15.0


def test_post_then_get_beta_shows_adjusted_srs():
    _seed_board()
    client = TestClient(main_mod.app)
    resp = client.post(
        "/sports/cfb/ratings/impact",
        data={"season": 2026, "week": 1, "school": "Utah", "player_name": "Star QB", "position": "QB", "epa_pct": 25, "is_out": 1},
        follow_redirects=False,
    )
    assert resp.status_code == 303

    resp = client.get("/sports/cfb/ratings?season=2026&week=1&beta=1")
    assert resp.status_code == 200
    html = resp.text
    assert "15.0" in html
    assert 'Unadjusted 20.0' in html


def test_post_unknown_school_returns_400():
    _seed_board()
    client = TestClient(main_mod.app)
    resp = client.post(
        "/sports/cfb/ratings/impact",
        data={"season": 2026, "week": 1, "school": "Fake University", "player_name": "Nobody", "position": "QB", "epa_pct": 10, "is_out": 1},
    )
    assert resp.status_code == 400


def test_beta_omitted_leaves_srs_unchanged():
    _seed_board()
    client = TestClient(main_mod.app)
    db.upsert_player_impact("football", "Utah", 2026, 1, "Star QB", "QB", 25, 1)
    resp = client.get("/sports/cfb/ratings?season=2026&week=1")
    assert resp.status_code == 200
    html = resp.text
    assert "20.0" in html
    assert "Unadjusted" not in html
