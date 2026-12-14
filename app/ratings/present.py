"""Values the ratings page shows. Stored SOR stays a probability."""

from __future__ import annotations

# ESPN sometimes uses a longer name than the school string on our board.
_ALIASES = {
    "southern california": "usc",
    "miami florida": "miami",
    "miami fl": "miami",
    "louisiana state": "lsu",
    "mississippi": "ole miss",
    "texas christian": "tcu",
    "brigham young": "byu",
    "southern methodist": "smu",
    "central florida": "ucf",
    "pittsburgh": "pitt",
    "connecticut": "uconn",
    "nevada las vegas": "unlv",
}


def _norm(name: str) -> str:
    text = (name or "").replace("&amp;", "&").replace(".", " ")
    text = text.replace("(", " ").replace(")", " ")
    return " ".join(text.split()).casefold()


def present_sor(value) -> float | None:
    """Turn the stored probability into a 0–1 score. Higher is a more impressive record.

    Stored SOR is the chance an average top-25 team would win at least as often
    on this schedule. One minus that chance is how often that team would finish
    with fewer wins.
    """
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:
        return None
    flipped = 1.0 - number
    if flipped < 0.0:
        return 0.0
    if flipped > 1.0:
        return 1.0
    return flipped


def match_committee_ranks(schools: list[str], teams: list[dict]) -> dict[str, int]:
    """Map a board school to its current Playoff Committee rank.

    ``teams`` uses the shape from ``parse_espn_rankings``: ``name`` and ``current``.
    A school outside the top 25 is left out of the result.
    """
    by_norm = {_norm(school): school for school in schools if school}
    found: dict[str, int] = {}
    for team in teams or []:
        if not isinstance(team, dict):
            continue
        try:
            rank = int(team.get("current"))
        except (TypeError, ValueError):
            continue
        if rank <= 0 or rank > 25:
            continue
        chosen = ""
        raw_names = (
            team.get("name"),
            team.get("location"),
            team.get("nickname"),
            team.get("displayName"),
            team.get("shortDisplayName"),
        )
        for raw in raw_names:
            key = _norm(str(raw or ""))
            if not key:
                continue
            if key in by_norm:
                chosen = by_norm[key]
                break
            alias = _ALIASES.get(key)
            if alias and alias in by_norm:
                chosen = by_norm[alias]
                break
        if chosen and chosen not in found:
            found[chosen] = rank
    return found
