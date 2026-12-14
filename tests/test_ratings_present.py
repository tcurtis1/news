"""Presentation of SOR and the Playoff Committee column."""

import pytest

from app.ratings.present import match_committee_ranks, present_sor


def test_present_sor_flips_so_higher_is_more_impressive():
    assert present_sor(0.011) == pytest.approx(0.989)
    assert present_sor(1) == 0.0
    assert present_sor(0) == 1.0
    assert present_sor(None) is None
    assert present_sor("nope") is None


def test_committee_match_uses_school_name_and_alias():
    schools = ["Utah", "USC", "Ole Miss", "Miami", "Sam Houston"]
    ranks = match_committee_ranks(schools, [
        {"name": "Utah", "current": 2},
        {"name": "Southern California", "current": 12},
        {"name": "Mississippi", "current": 21},
        {"name": "Miami", "current": 6},
        {"name": "Not A School", "current": 3},
        {"name": "Utah", "current": 99},
    ])
    assert ranks == {"Utah": 2, "USC": 12, "Ole Miss": 21, "Miami": 6}
    assert "Sam Houston" not in ranks
