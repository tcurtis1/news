"""Exercise the ratings refresh and board with local data and a fake engine."""

from contextlib import closing
import json

import httpx
import pytest

from app.ratings import api_client, db, pipeline, service


@pytest.fixture(autouse=True)
def local_storage(monkeypatch, tmp_path):
    monkeypatch.setenv("RATINGS_DB_PATH", str(tmp_path / "cache" / "ratings.db"))
    monkeypatch.delenv("CFBD_API_KEY", raising=False)

    def reject_network(*args, **kwargs):
        pytest.fail("The pipeline tests must run offline")

    monkeypatch.setattr(api_client.httpx, "get", reject_network)


def read(sql):
    with closing(db.get_connection()) as conn:
        return [dict(row) for row in conn.execute(sql)]


def fake_rating(value):
    return {
        "srs": value, "elo": 1500, "elo_peak": 1500, "massey": value, "colley": 0.5,
        "sos": 0, "sor": 0.5, "wins": 0, "losses": 0,
    }


def game(source_id, week, home="Utah", away="FCS State", home_points=20):
    return {
        "id": source_id, "week": week, "homeTeam": home, "awayTeam": away,
        "homePoints": home_points, "awayPoints": 0,
    }


def test_snake_case_basketball_game_normalizes():
    game = api_client.normalize_game(
        {
            "id": 9,
            "home_team": "Utah",
            "away_team": "BYU",
            "home_points": 70,
            "away_points": 68,
            "start_date": "2026-11-20T02:00:00Z",
            "conference_game": True,
            "venue": "Huntsman Center",
        },
        "basketball",
        2027,
    )
    assert game["home"] == "Utah"
    assert game["home_points"] == 70
    assert game["is_conference"] is True
    assert game["week"] is None


def test_weekly_refresh_is_cumulative_and_idempotent(monkeypatch):
    games = [
        game(2, 2, away="BYU"),
        game(1, 1),
        game(3, 3, home_points=None),
        {**game(4, 4), "isForfeit": True},
    ]
    monkeypatch.setattr(api_client, "fetch_games", lambda sport, season: games)
    monkeypatch.setattr(api_client, "fetch_teams", lambda sport, season: [
        {"school": "Utah", "classification": "fbs", "conference": "Big 12", "logos": ["utah.png"]},
        {"school": "FCS State", "classification": "FCS"},
    ])
    calls = []

    def fake_rate(games, *, sport):
        assert sport == "football"
        calls.append([item.copy() for item in games])
        scores = {"Utah": len(games), "BYU": 0, "FCS State": 10}
        return {school: fake_rating(scores[school]) for item in games for school in (item["home"], item["away"])}

    monkeypatch.setattr(pipeline, "rate_week", fake_rate)
    assert pipeline.refresh("football", 2026) == {"status": "ok", "games": 2, "weeks": 2}
    assert [[item["week"] for item in call] for call in calls] == [[1], [1, 2]]
    assert calls[0][0]["away_division"] == "fcs"
    assert calls[0][0]["away_points"] == 0

    games[0]["homePoints"] = 42
    assert pipeline.refresh("football", 2026) == {"status": "ok", "games": 2, "weeks": 2}
    assert len(read("SELECT * FROM raw_games")) == 4
    assert len(read("SELECT * FROM games")) == 3
    assert len(read("SELECT * FROM ratings")) == 5
    assert read("SELECT * FROM player_impact") == []
    raw = read("SELECT payload FROM raw_games WHERE source_id = '2'")[0]
    assert json.loads(raw["payload"]) == games[0]
    assert read("SELECT home_points FROM games WHERE source_id = '2'") == [{"home_points": 42}]
    assert read("SELECT status FROM pipeline_log") == [{"status": "ok"}, {"status": "ok"}]

    board = service.list_board("football", None, None)
    assert board["available"]
    assert board["season"] == 2026 and board["week"] == 2
    assert board["seasons"] == [2026] and board["weeks"] == [1, 2]
    assert [row["school"] for row in board["rows"]] == ["Utah", "BYU"]
    assert board["rows"][0]["spark"] == [1, 2]
    assert board["rows"][0]["conference"] == "Big 12"
    assert board["rows"][0]["logo"] == "utah.png"
    assert service.list_board("football", 2026, 1)["rows"][0]["srs"] == 1
    assert not service.list_board("football", 2026, 3)["available"]

    games[0]["homePoints"] = None
    assert pipeline.refresh("football", 2026) == {"status": "ok", "games": 1, "weeks": 1}
    assert service.list_board("football")["weeks"] == [1]


def test_basketball_week_zero_and_failed_refresh_rollback(monkeypatch):
    games = [game(1, None, away="Other College")]
    monkeypatch.setattr(api_client, "fetch_games", lambda sport, season: games)
    monkeypatch.setattr(api_client, "fetch_teams", lambda sport, season: [
        {"school": "Utah", "division": "Division I"},
        {"school": "Other College", "division": "Division II"},
    ])

    def fake_rate(games, *, sport):
        assert sport == "basketball"
        assert games[0]["week"] == 0
        assert games[0]["away_division"] == "other"
        return {"Utah": fake_rating(2), "Other College": fake_rating(3)}

    monkeypatch.setattr(pipeline, "rate_week", fake_rate)
    assert pipeline.refresh("basketball", 2026) == {"status": "ok", "games": 1, "weeks": 1}
    board = service.list_board("basketball")
    assert board["week"] == 0
    assert [row["school"] for row in board["rows"]] == ["Utah"]

    def fail_rating(*args, **kwargs):
        raise RuntimeError("rating failed")

    monkeypatch.setattr(pipeline, "rate_week", fail_rating)
    games[0]["homePoints"] = 42
    assert pipeline.refresh("basketball", 2026) == {"status": "error", "games": 0, "weeks": 0}
    assert read("SELECT home_points FROM games") == [{"home_points": 20}]
    assert service.list_board("basketball") == board
    assert read("SELECT message FROM pipeline_log WHERE status = 'error'") == [{"message": "rating failed"}]


def test_season_year_follows_the_sport_calendar():
    from datetime import date

    assert pipeline.season_for("football", date(2026, 12, 1)) == 2026
    assert pipeline.season_for("football", date(2026, 7, 1)) == 2025
    assert pipeline.season_for("basketball", date(2026, 12, 1)) == 2027
    assert pipeline.season_for("basketball", date(2026, 3, 1)) == 2026


def test_missing_key_uses_espn_scoreboard(monkeypatch):
    standings = {
        "name": "FBS",
        "children": [{
            "name": "Big 12",
            "isConference": True,
            "standings": {"entries": [{
                "team": {
                    "id": "254",
                    "location": "Utah",
                    "shortDisplayName": "Utah",
                    "logos": [{"href": "utah.png"}],
                },
            }]},
        }],
    }
    event = {
        "id": "1",
        "date": "2026-09-05T00:00:00Z",
        "season": {"year": 2026, "type": 2},
        "week": {"number": 1},
        "competitions": [{
            "conferenceCompetition": True,
            "venue": {"fullName": "Rice-Eccles Stadium"},
            "status": {"type": {"name": "STATUS_FINAL"}},
            "competitors": [
                {
                    "homeAway": "home", "score": "20",
                    "team": {"id": "254", "location": "Utah", "shortDisplayName": "Utah", "logo": "utah.png"},
                    "linescores": [{}, {}, {}, {}],
                },
                {
                    "homeAway": "away", "score": "0",
                    "team": {"id": "999", "location": "FCS State", "shortDisplayName": "FCS State"},
                    "linescores": [{}, {}, {}, {}],
                },
            ],
        }],
    }
    calendar = [{"label": "Regular Season", "value": "2", "entries": [{"value": "1"}]}]

    def fake_get(url, *, params, headers, timeout):
        assert timeout == 30
        if url.endswith("/standings"):
            body = standings
        else:
            assert params["groups"] == 80
            body = {
                "leagues": [{"calendar": calendar}],
                "events": [event] if params.get("week") == 1 and params.get("seasontype") == 2 else [],
            }
        return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    monkeypatch.setattr(api_client.httpx, "get", fake_get)
    assert pipeline.refresh("football", 2026) == {"status": "ok", "games": 1, "weeks": 1}
    assert read("SELECT status, message FROM pipeline_log") == [
        {"status": "ok", "message": "ESPN public scoreboard"},
    ]
    board = service.list_board("football")
    assert board["rows"][0]["school"] == "Utah"
    assert board["rows"][0]["logo"] == "utah.png"
    assert board["rows"][0]["conference"] == "Big 12"
    assert read("SELECT away_team, away_points FROM games") == [{"away_team": "FCS State", "away_points": 0}]


def test_api_endpoints_and_http_error(monkeypatch):
    calls = []
    monkeypatch.setenv("CFBD_API_KEY", "fake-test-key")

    def fake_get(url, *, params, headers, timeout):
        assert headers == {"Authorization": "Bearer fake-test-key"}
        assert timeout == 30
        calls.append((url, params))
        return httpx.Response(429 if len(calls) == 5 else 200, json=[], request=httpx.Request("GET", url))

    monkeypatch.setattr(api_client.httpx, "get", fake_get)
    assert api_client.fetch_games("football", 2026) == []
    assert api_client.fetch_teams("football", 2026) == []
    assert api_client.fetch_games("basketball", 2026) == []
    with pytest.raises(api_client.RatingsApiError, match="429"):
        api_client.fetch_teams("basketball", 2026)
    assert calls == [
        ("https://api.collegefootballdata.com/games", {"year": 2026, "seasonType": "regular"}),
        ("https://api.collegefootballdata.com/games", {"year": 2026, "seasonType": "postseason"}),
        ("https://api.collegefootballdata.com/teams", {"year": 2026}),
        ("https://api.collegebasketballdata.com/games", {"season": 2026}),
        ("https://api.collegebasketballdata.com/teams", {}),
    ]
