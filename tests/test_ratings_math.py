"""Closed-form checks for the college ratings engines."""

from app.ratings.engines import rate_week


def _one_game(**extra):
    game = {
        "home": "Home",
        "away": "Away",
        "home_points": 10,
        "away_points": 0,
        "week": 1,
        "home_division": "fbs",
        "away_division": "fbs",
        "is_forfeit": False,
    }
    game.update(extra)
    return game


def test_one_game_closed_forms():
    rows = rate_week([_one_game()], sport="football")
    assert rows["Home"]["srs"] == pytest_approx(5)
    assert rows["Away"]["srs"] == pytest_approx(-5)
    assert rows["Home"]["massey"] == pytest_approx(5)
    assert rows["Away"]["massey"] == pytest_approx(-5)
    assert rows["Home"]["colley"] == pytest_approx(0.625)
    assert rows["Away"]["colley"] == pytest_approx(0.375)
    assert (rows["Home"]["wins"], rows["Home"]["losses"]) == (1, 0)
    assert (rows["Away"]["wins"], rows["Away"]["losses"]) == (0, 1)
    assert abs(rows["Home"]["srs"] + rows["Away"]["srs"]) < 1e-6


def test_forfeit_is_ignored():
    base = rate_week([_one_game()], sport="football")
    with_forfeit = rate_week(
        [_one_game(), _one_game(home="Home", away="Other", home_points=70, away_points=0, is_forfeit=True)],
        sport="football",
    )
    assert with_forfeit["Home"]["srs"] == pytest_approx(base["Home"]["srs"])
    assert "Other" not in with_forfeit


def test_elo_moves_toward_the_winner_and_tracks_peak():
    rows = rate_week([_one_game()], sport="football")
    assert rows["Home"]["elo"] > 1500
    assert rows["Away"]["elo"] < 1500
    assert rows["Home"]["elo_peak"] == pytest_approx(rows["Home"]["elo"])


def test_football_elo_counts_the_margin_and_basketball_does_not():
    close = rate_week([_one_game(home_points=3, away_points=0)], sport="football")
    blowout = rate_week([_one_game(home_points=40, away_points=0)], sport="football")
    assert blowout["Home"]["elo"] > close["Home"]["elo"]
    assert close["Away"]["elo"] > blowout["Away"]["elo"]
    football = rate_week([_one_game()], sport="football")
    basketball = rate_week(
        [_one_game(home_division="d1", away_division="d1")],
        sport="basketball",
    )
    # Same 10–0 game. Football's margin factor is above 1, so it moves farther.
    assert football["Home"]["elo"] > basketball["Home"]["elo"]
    assert basketball["Home"]["elo"] == pytest_approx(1514.622, tol=0.01)
    assert football["Home"]["elo"] == pytest_approx(1531.554, tol=0.01)


def test_football_srs_uses_the_published_margin_bounds():
    blowout = rate_week([_one_game(home_points=40, away_points=0)], sport="football")
    assert blowout["Home"]["srs"] == pytest_approx(12)
    assert blowout["Away"]["srs"] == pytest_approx(-12)
    # Massey keeps the raw margin. SRS is the capped one.
    assert blowout["Home"]["massey"] == pytest_approx(20)
    nailbiter = rate_week([_one_game(home_points=1, away_points=0)], sport="football")
    assert nailbiter["Home"]["srs"] == pytest_approx(3.5)
    assert nailbiter["Away"]["srs"] == pytest_approx(-3.5)


def test_fcs_opponents_share_one_football_srs():
    rows = rate_week(
        [
            _one_game(home="Alpha", away="Idaho", home_points=21, away_points=0, away_division="fcs"),
            _one_game(home="Beta", away="Yale", home_points=21, away_points=0, away_division="fcs"),
        ],
        sport="football",
    )
    assert rows["Alpha"]["srs"] == pytest_approx(0)
    assert rows["Beta"]["srs"] == pytest_approx(0)
    assert rows["Idaho"]["srs"] == pytest_approx(-21)
    assert rows["Yale"]["srs"] == pytest_approx(rows["Idaho"]["srs"])


def test_basketball_srs_ignores_non_division_one():
    rows = rate_week(
        [
            _one_game(home="Duke", away="Cupcake", home_points=40, away_points=0, home_division="d1", away_division="other"),
            _one_game(home="Duke", away="UNC", home_points=10, away_points=0, home_division="d1", away_division="d1"),
        ],
        sport="basketball",
    )
    assert rows["Duke"]["srs"] == pytest_approx(5)
    assert rows["UNC"]["srs"] == pytest_approx(-5)
    assert rows["Cupcake"]["srs"] == pytest_approx(0)


def test_fcs_anchor_starts_lower():
    rows = rate_week([_one_game(away_division="fcs")], sport="football")
    # Away began at 1200 and lost, so it stays under the FBS start.
    assert rows["Away"]["elo"] < 1200
    assert rows["Home"]["elo"] > 1500


def pytest_approx(value, tol=1e-6):
    class _Approx:
        def __eq__(self, other):
            return abs(float(other) - float(value)) <= tol

        def __repr__(self):
            return f"approx({value})"

    return _Approx()
