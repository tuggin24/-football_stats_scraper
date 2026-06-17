from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass


COMPETITION_ALIASES = {
    "mls": 104,
    "major league soccer": 104,
    "laliga": 11,
    "la liga": 11,
    "premier league": 2,
    "premier": 2,
    "serie a": 17,
    "bundesliga": 25,
    "ligue 1": 13,
    "champions league": 572,
    "champions": 572,
}


@dataclass(frozen=True)
class NaturalQuery:
    intent: str
    player: str | None = None
    team: str | None = None
    context_name: str | None = None
    context_type: str | None = None
    competition_id: int | None = None
    limit: int | None = None

    def report_context(self) -> dict[str, str | int | None]:
        return {
            "name": self.context_name,
            "type": self.context_type,
            "competition_id": self.competition_id,
        }


class QueryInterpreterError(ValueError):
    pass


class NaturalQueryInterpreter:
    def parse(self, query: str) -> NaturalQuery:
        normalized = self.normalize(query)
        if not normalized:
            raise QueryInterpreterError("La consulta esta vacia.")

        if "ultimos" in normalized and "partidos" in normalized:
            return self.parse_last_matches(normalized)

        remainder = self.extract_after_report_marker(normalized)
        if not remainder:
            raise QueryInterpreterError(
                "No pude entender la consulta. Prueba: --ask \"datos de messi en MLS\""
            )

        player, context = self.split_player_context(remainder)
        if not player:
            raise QueryInterpreterError("No pude detectar el jugador en la consulta.")

        context_name = context.strip() if context else None
        context_type = None
        competition_id = None

        if context_name:
            if context_name.startswith("seleccion "):
                context_name = context_name.removeprefix("seleccion ").strip()
                context_type = "international"
            elif context_name.startswith("seleccion de "):
                context_name = context_name.removeprefix("seleccion de ").strip()
                context_type = "international"

            competition_id = COMPETITION_ALIASES.get(context_name)
            if competition_id is not None:
                context_type = "competition"

        return NaturalQuery(
            intent="player_report",
            player=player,
            context_name=context_name,
            context_type=context_type,
            competition_id=competition_id,
        )

    def parse_last_matches(self, text: str) -> NaturalQuery:
        limit = self.extract_limit(text) or 10
        team = self.extract_last_matches_team(text)
        if not team:
            raise QueryInterpreterError(
                "No pude detectar el equipo o seleccion. Prueba: --ask \"ultimos 10 partidos de la seleccion de portugal\""
            )

        context_type = None
        if team.startswith("seleccion "):
            team = team.removeprefix("seleccion ").strip()
            context_type = "international"

        return NaturalQuery(
            intent="last_matches",
            team=team,
            context_name=team,
            context_type=context_type,
            limit=limit,
        )

    def extract_after_report_marker(self, text: str) -> str | None:
        match = re.search(r"(?:datos|estadisticas|reporte|informacion)\s+de\s+(.+)", text)
        return match.group(1).strip() if match else None

    def extract_limit(self, text: str) -> int | None:
        match = re.search(r"\b(\d{1,2})\b", text)
        if not match:
            return None
        return max(1, min(int(match.group(1)), 50))

    def extract_last_matches_team(self, text: str) -> str | None:
        selection_match = re.search(r"partidos\s+de\s+(?:la\s+)?seleccion(?:\s+de)?\s+(.+)$", text)
        if selection_match:
            return f"seleccion {selection_match.group(1).strip()}"

        team_match = re.search(r"partidos\s+de\s+(.+)$", text)
        if team_match:
            return team_match.group(1).strip()
        return None

    def split_player_context(self, text: str) -> tuple[str, str | None]:
        selection_match = re.search(r"\s+(?:en|con)\s+(?:la\s+)?seleccion(?:\s+de)?\s+(.+)$", text)
        if selection_match:
            return text[: selection_match.start()].strip(), f"seleccion {selection_match.group(1).strip()}"

        context_match = re.search(r"\s+en\s+(.+)$", text)
        if context_match:
            return text[: context_match.start()].strip(), context_match.group(1).strip()

        return text.strip(), None

    def normalize(self, text: str) -> str:
        decomposed = unicodedata.normalize("NFKD", text.strip().lower())
        ascii_text = "".join(char for char in decomposed if not unicodedata.combining(char))
        return re.sub(r"\s+", " ", ascii_text).strip()
