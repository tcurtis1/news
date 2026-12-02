"""Public read interface for college ratings pages."""

from .db import list_board, list_player_impact, upsert_player_impact

__all__ = ["list_board", "list_player_impact", "upsert_player_impact"]
