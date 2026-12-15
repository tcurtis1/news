"""SRS, Elo, Massey, Colley, SOS, and SOR for one set of games."""

from __future__ import annotations

import math
from typing import Iterable

import numpy as np

ELO_K = 32
ELO_START_RATED = 1500.0
ELO_START_OTHER = 1200.0
HOME_FIELD = {"football": 55.0, "basketball": 30.0}
SOR_SCALE = {"football": 14.0, "basketball": 11.0}


def _counted(games: Iterable[dict]) -> list[dict]:
    out = []
    for game in games:
        if game.get("is_forfeit"):
            continue
        if game.get("home_points") is None or game.get("away_points") is None:
            continue
        out.append(game)
    out.sort(key=lambda g: (g.get("week") or 0, str(g.get("home") or ""), str(g.get("away") or "")))
    return out


def _rated_division(division: str, sport: str) -> bool:
    label = (division or "").strip().lower()
    if sport == "basketball":
        return label in ("", "d1")
    return label in ("", "fbs")


def _index(names: list[str]) -> dict[str, int]:
    ordered = sorted(set(names))
    return {name: i for i, name in enumerate(ordered)}


def _solve(matrix: np.ndarray, target: np.ndarray) -> np.ndarray:
    solution, *_ = np.linalg.lstsq(matrix, target, rcond=None)
    return solution


# Sports-Reference college football SRS: a win counts as at least 7 and at most 24.
FOOTBALL_MARGIN_MIN = 7.0
FOOTBALL_MARGIN_MAX = 24.0
_NON_MAJOR = "\x00non-major"


def _football_margin(margin: float) -> float:
    if margin == 0:
        return 0.0
    sign = 1.0 if margin > 0 else -1.0
    return sign * min(FOOTBALL_MARGIN_MAX, max(FOOTBALL_MARGIN_MIN, abs(margin)))


def _srs(games: list[dict], names: list[str], sport: str) -> dict[str, float]:
    """Points versus an average rated team.

    Football follows the published Sports-Reference rule: margins are clamped
    to 7–24, and every non-FBS opponent shares one rating. Basketball drops
    non-Division I games and uses the raw margin. Zero is the mean of the
    rated teams.
    """
    equations: list[tuple[str, str, float]] = []
    pooled: list[str] = []
    for game in games:
        home = game["home"]
        away = game["away"]
        if home == away:
            continue
        home_rated = _rated_division(str(game.get("home_division") or ""), sport)
        away_rated = _rated_division(str(game.get("away_division") or ""), sport)
        if sport == "basketball" and not (home_rated and away_rated):
            continue
        margin = float(game["home_points"]) - float(game["away_points"])
        home_name, away_name = home, away
        if sport == "football":
            margin = _football_margin(margin)
            if not home_rated:
                home_name = _NON_MAJOR
                pooled.append(home)
            if not away_rated:
                away_name = _NON_MAJOR
                pooled.append(away)
            if home_name == away_name:
                continue
        equations.append((home_name, away_name, margin))

    result = {name: 0.0 for name in names}
    if not equations:
        return result
    involved = sorted({side for home, away, _margin in equations for side in (home, away)})
    index = _index(involved)
    rows = []
    target = []
    for home, away, margin in equations:
        row = [0.0] * len(index)
        row[index[home]] = 1.0
        row[index[away]] = -1.0
        rows.append(row)
        target.append(margin)
    constraint = [0.0 if name == _NON_MAJOR else 1.0 for name in involved]
    if not any(constraint):
        constraint = [1.0] * len(involved)
    rows.append(constraint)
    target.append(0.0)
    solution = _solve(np.asarray(rows, dtype=float), np.asarray(target, dtype=float))
    for name, i in index.items():
        if name == _NON_MAJOR:
            continue
        if name in result:
            result[name] = float(solution[i])
    if _NON_MAJOR in index:
        shared = float(solution[index[_NON_MAJOR]])
        for school in pooled:
            if school in result:
                result[school] = shared
    return result


def _sos(games: list[dict], srs: dict[str, float]) -> dict[str, float]:
    totals: dict[str, list[float]] = {name: [] for name in srs}
    for game in games:
        home, away = game["home"], game["away"]
        if home in srs and away in srs and home != away:
            totals[home].append(srs[away])
            totals[away].append(srs[home])
    return {name: (sum(vals) / len(vals) if vals else 0.0) for name, vals in totals.items()}


def _massey(games: list[dict], names: list[str]) -> dict[str, float]:
    index = _index(names)
    size = len(index)
    if size == 0:
        return {}
    matrix = np.zeros((size, size), dtype=float)
    target = np.zeros(size, dtype=float)
    for game in games:
        home, away = game["home"], game["away"]
        if home not in index or away not in index or home == away:
            continue
        i, j = index[home], index[away]
        margin = float(game["home_points"]) - float(game["away_points"])
        matrix[i, i] += 1
        matrix[j, j] += 1
        matrix[i, j] -= 1
        matrix[j, i] -= 1
        target[i] += margin
        target[j] -= margin
    last = size - 1
    matrix[last, :] = 1.0
    target[last] = 0.0
    solution = _solve(matrix, target)
    return {name: float(solution[i]) for name, i in index.items()}


def _colley(games: list[dict], names: list[str]) -> dict[str, float]:
    index = _index(names)
    size = len(index)
    if size == 0:
        return {}
    matrix = np.zeros((size, size), dtype=float)
    target = np.ones(size, dtype=float)
    wins = {name: 0 for name in index}
    losses = {name: 0 for name in index}
    played = {name: 0 for name in index}
    for game in games:
        home, away = game["home"], game["away"]
        if home not in index or away not in index or home == away:
            continue
        i, j = index[home], index[away]
        played[home] += 1
        played[away] += 1
        matrix[i, j] -= 1
        matrix[j, i] -= 1
        hp, ap = float(game["home_points"]), float(game["away_points"])
        if hp > ap:
            wins[home] += 1
            losses[away] += 1
        elif ap > hp:
            wins[away] += 1
            losses[home] += 1
        else:
            wins[home] += 0.5
            wins[away] += 0.5
            losses[home] += 0.5
            losses[away] += 0.5
    for name, i in index.items():
        matrix[i, i] = 2 + played[name]
        target[i] = 1 + 0.5 * (wins[name] - losses[name])
    solution = _solve(matrix, target)
    return {name: float(solution[i]) for name, i in index.items()}


def _records(games: list[dict], names: list[str]) -> dict[str, tuple[int, int]]:
    record = {name: [0, 0] for name in names}
    for game in games:
        home, away = game["home"], game["away"]
        if home not in record or away not in record:
            continue
        hp, ap = float(game["home_points"]), float(game["away_points"])
        if hp > ap:
            record[home][0] += 1
            record[away][1] += 1
        elif ap > hp:
            record[away][0] += 1
            record[home][1] += 1
    return {name: (wins, losses) for name, (wins, losses) in record.items()}


def _football_mov_multiplier(margin: float, winner_elo_diff: float) -> float:
    """FiveThirtyEight margin multiplier. Winner Elo diff includes home field.

    A one-point win stays near 1. A blowout is larger, and a favorite who was
    already far ahead gets less credit for the same margin.
    """
    gap = abs(margin)
    if gap == 0:
        return 1.0
    denom = winner_elo_diff * 0.001 + 2.2
    if denom < 0.5:
        denom = 0.5
    return math.log(gap + 1.0) * (2.2 / denom)


def _elo(games: list[dict], sport: str) -> tuple[dict[str, float], dict[str, float]]:
    ratings: dict[str, float] = {}
    peaks: dict[str, float] = {}
    divisions: dict[str, str] = {}
    hfa = HOME_FIELD.get(sport, 0.0)
    count_margin = sport == "football"

    def ensure(name: str, division: str) -> None:
        divisions.setdefault(name, division or "")
        if name not in ratings:
            start = ELO_START_RATED if _rated_division(divisions[name], sport) else ELO_START_OTHER
            ratings[name] = start
            peaks[name] = start

    for game in games:
        ensure(game["home"], str(game.get("home_division") or ""))
        ensure(game["away"], str(game.get("away_division") or ""))
        ra = ratings[game["home"]]
        rb = ratings[game["away"]]
        expected_home = 1.0 / (1.0 + 10 ** ((rb - (ra + hfa)) / 400.0))
        hp, ap = float(game["home_points"]), float(game["away_points"])
        if hp > ap:
            score_home = 1.0
            winner_diff = (ra + hfa) - rb
        elif hp < ap:
            score_home = 0.0
            winner_diff = rb - (ra + hfa)
        else:
            score_home = 0.5
            winner_diff = 0.0
        mult = _football_mov_multiplier(hp - ap, winner_diff) if count_margin else 1.0
        ratings[game["home"]] = ra + ELO_K * mult * (score_home - expected_home)
        ratings[game["away"]] = rb + ELO_K * mult * ((1.0 - score_home) - (1.0 - expected_home))
        peaks[game["home"]] = max(peaks[game["home"]], ratings[game["home"]])
        peaks[game["away"]] = max(peaks[game["away"]], ratings[game["away"]])
    return ratings, peaks


def _poisson_at_least(probs: list[float], wins: int) -> float:
    if wins <= 0:
        return 1.0
    if not probs:
        return 0.0
    dist = [1.0]
    for prob in probs:
        nxt = [0.0] * (len(dist) + 1)
        for count, mass in enumerate(dist):
            nxt[count] += mass * (1.0 - prob)
            nxt[count + 1] += mass * prob
        dist = nxt
    return float(sum(dist[wins:]))


def _sor(games: list[dict], srs: dict[str, float], records: dict[str, tuple[int, int]], sport: str) -> dict[str, float]:
    if not srs:
        return {}
    ranked = sorted(srs.values(), reverse=True)
    top = ranked[:25]
    r25 = sum(top) / len(top)
    scale = SOR_SCALE.get(sport, 14.0)
    by_team: dict[str, list[float]] = {name: [] for name in srs}
    for game in games:
        home, away = game["home"], game["away"]
        if home not in srs or away not in srs or home == away:
            continue
        by_team[home].append(1.0 / (1.0 + math.exp(-(r25 - srs[away]) / scale)))
        by_team[away].append(1.0 / (1.0 + math.exp(-(r25 - srs[home]) / scale)))
    return {
        name: _poisson_at_least(probs, records.get(name, (0, 0))[0])
        for name, probs in by_team.items()
    }


def rate_week(games: list[dict], *, sport: str) -> dict[str, dict]:
    """School -> rating fields. See app/ratings/CONTRACT.md."""
    counted = _counted(games)
    names = []
    for game in counted:
        names.append(game["home"])
        names.append(game["away"])
    names = sorted(set(names))
    if not names:
        return {}
    srs = _srs(counted, names, sport)
    massey = _massey(counted, names)
    colley = _colley(counted, names)
    sos = _sos(counted, srs)
    elo, peak = _elo(counted, sport)
    records = _records(counted, names)
    sor = _sor(counted, srs, records, sport)
    rows = {}
    for name in names:
        wins, losses = records.get(name, (0, 0))
        rows[name] = {
            "srs": srs.get(name, 0.0),
            "elo": elo.get(name, ELO_START_RATED),
            "elo_peak": peak.get(name, elo.get(name, ELO_START_RATED)),
            "massey": massey.get(name, 0.0),
            "colley": colley.get(name, 0.5),
            "sos": sos.get(name, 0.0),
            "sor": sor.get(name, 0.0),
            "wins": wins,
            "losses": losses,
        }
    return rows
