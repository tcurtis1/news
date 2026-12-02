"""Player-impact penalty adjustment for ratings."""


def apply_penalty(row: dict, penalty: float) -> dict:
    if penalty <= 0:
        return dict(row)
    out = dict(row)
    factor = 1 - penalty
    if "srs" in row:
        out["srs"] = row["srs"] * factor
    if "massey" in row:
        out["massey"] = row["massey"] * factor
    if "elo" in row:
        out["elo"] = 1500 + (row["elo"] - 1500) * factor
    if "colley" in row:
        out["colley"] = 0.5 + (row["colley"] - 0.5) * factor
    if "elo_peak" in row and row["elo_peak"] is not None:
        out["elo_peak"] = 1500 + (row["elo_peak"] - 1500) * factor
    return out
