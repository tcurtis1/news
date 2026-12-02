#!/usr/bin/env python3
"""Refresh college football and basketball ratings for their current seasons."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ratings.pipeline import refresh, season_for


def main() -> int:
    seasons = {
        "football": season_for("football"),
        "basketball": season_for("basketball"),
    }
    failed = False
    for sport, season in seasons.items():
        result = refresh(sport, season)
        print(f"{sport} {season} {result['status']} ({result['games']} games, {result['weeks']} weeks)")
        failed |= result["status"] == "error"
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
