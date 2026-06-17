from __future__ import annotations

import logging
import re
from typing import Any


class StatsCleaner:
    def __init__(self, logger: logging.Logger) -> None:
        self.logger = logger

    def clean(
        self,
        records: list[dict[str, Any]],
        players: list[str] | None = None,
        teams: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        cleaned = [self.clean_record(record) for record in records]
        filtered = self.filter_records(cleaned, players=players, teams=teams)
        self.logger.info("Cleaned %s record(s); %s after filters", len(cleaned), len(filtered))
        return filtered

    def clean_record(self, record: dict[str, Any]) -> dict[str, Any]:
        cleaned: dict[str, Any] = {}
        for key, value in record.items():
            normalized_key = self.normalize_key(str(key))
            cleaned[normalized_key] = self.normalize_value(value)
        return cleaned

    def normalize_key(self, key: str) -> str:
        key = key.strip().lower()
        key = re.sub(r"[^a-z0-9]+", "_", key)
        return key.strip("_") or "unknown"

    def normalize_value(self, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, float) and value != value:
            return None
        if not isinstance(value, str):
            return value

        stripped = value.strip()
        if stripped in {"", "-", "N/A", "n/a"}:
            return None
        number_candidate = stripped.replace(",", "")
        if re.fullmatch(r"-?\d+", number_candidate):
            return int(number_candidate)
        if re.fullmatch(r"-?\d+\.\d+", number_candidate):
            return float(number_candidate)
        return stripped

    def filter_records(
        self,
        records: list[dict[str, Any]],
        players: list[str] | None = None,
        teams: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        players = [player.lower() for player in players or []]
        teams = [team.lower() for team in teams or []]
        if not players and not teams:
            return records

        filtered: list[dict[str, Any]] = []
        for record in records:
            haystack = " ".join(str(value).lower() for value in record.values())
            player_match = any(player in haystack for player in players)
            team_match = any(team in haystack for team in teams)
            if player_match or team_match:
                filtered.append(record)
        return filtered
