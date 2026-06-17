from __future__ import annotations

import re
from typing import Any


class CompetitorMatchesTextReporter:
    def build(self, payloads: list[dict[str, Any]], limit: int = 10) -> str:
        sections: list[str] = []
        for payload in payloads:
            competitor = payload.get("_resolved_competitor") or {}
            games = self.extract_games(payload, competitor.get("id"), limit)
            sections.append(self.build_competitor_report(competitor, games, limit))
        return "\n\n".join(section for section in sections if section).strip() + "\n"

    def build_competitor_report(self, competitor: dict[str, Any], games: list[dict[str, Any]], limit: int) -> str:
        name = self.display(competitor.get("name"))
        lines = [f"ULTIMOS {limit} PARTIDOS - {name}", "=" * 72]
        lines.append(f"ID: {self.display(competitor.get('id'))}")
        if competitor.get("mainCompetitionId"):
            lines.append(f"Competicion principal ID: {self.display(competitor.get('mainCompetitionId'))}")

        if not games:
            lines.append("")
            lines.append("No encontre partidos en la respuesta de 365scores para este equipo/seleccion.")
            return "\n".join(lines)

        lines.append("")
        for index, game in enumerate(games, start=1):
            home = game.get("homeCompetitor") or {}
            away = game.get("awayCompetitor") or {}
            lines.append(
                f"{index}. {self.display(game.get('startTime'))} | "
                f"{self.display(game.get('competitionDisplayName') or game.get('competitionName'))}"
            )
            lines.append(
                f"   {self.display(home.get('name'))} {self.display_score(home.get('score'))}-"
                f"{self.display_score(away.get('score'))} {self.display(away.get('name'))}"
            )
            lines.append(f"   Estado: {self.display(game.get('statusText') or game.get('shortStatusText'))}")
            stats = self.game_stats_lines(game)
            if stats:
                lines.append(f"   Estadisticas: {'; '.join(stats)}")
        return "\n".join(lines)

    def extract_games(self, payload: dict[str, Any], competitor_id: int | None, limit: int) -> list[dict[str, Any]]:
        raw_games = payload.get("games") or payload.get("Games") or []
        games = [game for game in raw_games if isinstance(game, dict)]
        if competitor_id is not None:
            games = [game for game in games if self.contains_competitor(game, competitor_id)]
        final_games = [game for game in games if game.get("statusGroup") == 4 or self.normalize_text(game.get("statusText")) in {"finalizado", "final"}]
        games = final_games or games
        games.sort(key=lambda game: self.display(game.get("startTime")), reverse=True)
        return games[:limit]

    def contains_competitor(self, game: dict[str, Any], competitor_id: int) -> bool:
        home = game.get("homeCompetitor") or {}
        away = game.get("awayCompetitor") or {}
        return home.get("id") == competitor_id or away.get("id") == competitor_id

    def game_stats_lines(self, game: dict[str, Any]) -> list[str]:
        enriched_stats = self.enriched_game_stats_lines(game)
        if enriched_stats:
            return enriched_stats

        stats = game.get("statistics") or game.get("stats") or []
        if isinstance(stats, dict):
            stats = stats.get("items") or stats.get("statistics") or []
        lines: list[str] = []
        for stat in stats if isinstance(stats, list) else []:
            if not isinstance(stat, dict):
                continue
            name = stat.get("name") or stat.get("title") or stat.get("typeName")
            value = stat.get("value") or stat.get("homeValue")
            away_value = stat.get("awayValue")
            if not name or value is None:
                continue
            if away_value is not None:
                lines.append(f"{self.display(name)} {self.display(value)}-{self.display(away_value)}")
            else:
                lines.append(f"{self.display(name)}: {self.display(value)}")
        return lines

    def enriched_game_stats_lines(self, game: dict[str, Any]) -> list[str]:
        payload = game.get("_stats_payload") or {}
        stats = payload.get("statistics") or []
        if not stats:
            return []

        home_id = (game.get("homeCompetitor") or {}).get("id")
        away_id = (game.get("awayCompetitor") or {}).get("id")
        wanted = {
            "posesion": "Posesion",
            "goles esperados": "xG",
            "total remates": "Remates",
            "remates a puerta": "Remates al arco",
            "remates al arco": "Remates al arco",
            "corners": "Corners",
            "saques de esquina": "Corners",
            "faltas": "Faltas",
            "tarjetas amarillas": "Amarillas",
            "tarjetas rojas": "Rojas",
        }
        grouped: dict[str, dict[str, Any]] = {}
        for stat in stats:
            if not isinstance(stat, dict):
                continue
            normalized_name = self.normalize_text(stat.get("name"))
            if normalized_name not in wanted:
                continue
            label = wanted[normalized_name]
            grouped.setdefault(label, {})[stat.get("competitorId")] = stat.get("value")

        lines: list[str] = []
        labels = list(dict.fromkeys(wanted.values()))
        for label in labels:
            values = grouped.get(label)
            if not values:
                continue
            home_value = values.get(home_id)
            away_value = values.get(away_id)
            if home_value is None and away_value is None:
                continue
            lines.append(f"{label}: {self.display(home_value)}-{self.display(away_value)}")
        return lines

    def display_score(self, value: Any) -> str:
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return self.display(value)

    def normalize_text(self, value: Any) -> str:
        if value is None:
            return ""
        text = str(value).lower()
        replacements = str.maketrans("áéíóúüñ", "aeiouun")
        return text.translate(replacements)

    def display(self, value: Any) -> str:
        if value is None or value == "":
            return "-"
        return str(value)


class PlayerTextReporter:
    def build(self, payloads: list[dict[str, Any]], context: dict[str, Any] | None = None) -> str:
        sections: list[str] = []
        for payload in payloads:
            competition_lookup = {item.get("id"): item for item in payload.get("competitions", [])}
            competitor_lookup = {item.get("id"): item for item in payload.get("competitors", [])}
            for athlete in payload.get("athletes", []):
                sections.append(self.build_athlete_report(athlete, competition_lookup, competitor_lookup, context or {}))
        return "\n\n".join(section for section in sections if section).strip() + "\n"

    def build_athlete_report(
        self,
        athlete: dict[str, Any],
        competition_lookup: dict[int, dict[str, Any]],
        competitor_lookup: dict[int, dict[str, Any]],
        context: dict[str, Any],
    ) -> str:
        lines: list[str] = []
        team = competitor_lookup.get(athlete.get("clubId"), {})
        position = athlete.get("formationPosition") or athlete.get("position") or {}

        lines.append(f"REPORTE DE JUGADOR: {self.display(athlete.get('name'))}")
        lines.append("=" * 72)
        lines.append(f"ID: {self.display(athlete.get('id'))}")
        lines.append(f"Nombre corto: {self.display(athlete.get('shortName'))}")
        lines.append(f"Edad: {self.display(athlete.get('age'))}")
        lines.append(f"Nacionalidad: {self.display(athlete.get('nationalityName'))}")
        lines.append(f"Equipo actual: {self.display(team.get('name') or athlete.get('clubName'))}")
        lines.append(f"Posicion: {self.display(position.get('name'))}")
        lines.append(f"Dorsal: {self.display(athlete.get('jerseyNum'))}")
        lines.append(f"Contrato hasta: {self.display(athlete.get('contractUntil'))}")
        lines.append(f"Seleccion: {self.display(athlete.get('nationalTeamStatsText'))}")
        if context.get("name"):
            lines.append(f"Enfoque del reporte: {self.display(context.get('name'))}")
        if athlete.get("shortBio"):
            lines.append(f"Bio: {athlete['shortBio']}")

        details = athlete.get("playerDetails") or []
        if details:
            lines.append("")
            lines.append("DETALLES")
            lines.append("-" * 72)
            for detail in details:
                lines.append(f"{self.display(detail.get('title'))}: {self.display(detail.get('value'))}")

        injury = athlete.get("injury") or {}
        if injury:
            lines.append("")
            lines.append("LESION")
            lines.append("-" * 72)
            lines.append(f"Nombre: {self.display(injury.get('name'))}")
            lines.append(f"Inicio: {self.display(injury.get('startDate'))}")
            lines.append(f"Retorno esperado: {self.display(injury.get('expectedReturn'))}")

        lines.extend(self.highlight_stats_lines(athlete, competition_lookup, context))
        lines.extend(self.last_matches_lines(athlete, context))
        lines.extend(self.career_lines(athlete, context))
        if context.get("type") != "international":
            lines.extend(self.transfer_lines(athlete, competitor_lookup))
        lines.extend(self.trophy_lines(athlete, context))
        return "\n".join(lines)

    def highlight_stats_lines(
        self,
        athlete: dict[str, Any],
        competition_lookup: dict[int, dict[str, Any]],
        context: dict[str, Any],
    ) -> list[str]:
        lines: list[str] = []
        for competition_stats in athlete.get("highlightStats", []) or []:
            competition = competition_lookup.get(competition_stats.get("competitionId"), {})
            stats = competition_stats.get("stats", []) or []
            stats_by_name = {stat.get("name"): stat.get("value") for stat in stats}
            appearances = self.numeric_value(stats_by_name.get("Apariciones"))
            minutes = self.numeric_value(stats_by_name.get("Minutos jugados"))
            competition_name = competition.get("name") or competition_stats.get("name")
            if not self.include_competition(competition_stats, competition_name, context):
                continue

            lines.append("")
            lines.append(f"ESTADISTICAS - {self.display(competition_name)}")
            lines.append("-" * 72)
            lines.append(f"Temporada: {self.display(competition_stats.get('seasonNum'))}")
            lines.append(f"Partidos usados para promedio: {self.display(appearances)}")
            if minutes is not None:
                lines.append(f"Minutos usados para promedio por 90: {self.format_number(minutes)}")
            lines.append("")
            lines.append(f"{'Metrica':32} {'Total':>12} {'Prom/partido':>14} {'Por 90':>10}")
            lines.append(f"{'-' * 32} {'-' * 12:>12} {'-' * 14:>14} {'-' * 10:>10}")
            for stat in sorted(stats, key=lambda item: item.get("order") or 9999):
                name = self.display(stat.get("name"))
                value = stat.get("value")
                numeric = self.numeric_value(value)
                per_match = self.average(numeric, appearances, name)
                per_90 = self.per_90(numeric, minutes, name)
                lines.append(
                    f"{name[:32]:32} {self.display(value):>12} {self.display_number(per_match):>14} {self.display_number(per_90):>10}"
                )
        if not lines and context.get("name"):
            return ["", "ESTADISTICAS", "-" * 72, f"No encontre estadisticas especificas para: {self.display(context.get('name'))}"]
        return lines

    def last_matches_lines(self, athlete: dict[str, Any], context: dict[str, Any]) -> list[str]:
        games = ((athlete.get("lastMatches") or {}).get("games") or [])[:5]
        if context.get("type") == "international" and context.get("name"):
            games = [game for game in games if self.match_contains_team(game, context["name"])]
        elif context.get("competition_id") is not None:
            games = [game for game in games if (game.get("game") or {}).get("competitionId") == context["competition_id"]]
        elif context.get("name"):
            games = [game for game in games if self.normalize_text(context["name"]) in self.normalize_text((game.get("game") or {}).get("competitionDisplayName"))]
        if not games:
            return []
        labels = {229: "Min", 226: "Goles", 225: "Asist", 0: "Rating", 1: "Tipo 1"}
        lines = ["", "ULTIMOS PARTIDOS", "-" * 72]
        for item in games:
            game = item.get("game") or {}
            home = game.get("homeCompetitor") or {}
            away = game.get("awayCompetitor") or {}
            stats = []
            for stat in item.get("athleteStats", []) or []:
                if not stat:
                    continue
                label = labels.get(stat.get("type"), f"Tipo {stat.get('type')}")
                stats.append(f"{label}: {self.display(stat.get('value'))}")
            lines.append(
                f"{self.display(game.get('startTime'))} | {self.display(home.get('name'))} "
                f"{self.display(home.get('score'))}-{self.display(away.get('score'))} "
                f"{self.display(away.get('name'))} | {', '.join(stats) if stats else 'Sin stats'}"
            )
        return lines

    def career_lines(self, athlete: dict[str, Any], context: dict[str, Any]) -> list[str]:
        if context.get("type") == "international":
            return []
        seasons = (athlete.get("careerStats") or {}).get("seasons") or []
        lines = ["", "CARRERA", "-" * 72]
        has_rows = False
        for season in seasons:
            tables = ((season.get("stats") or {}).get("tables") or [])
            if not tables:
                continue
            season_lines: list[str] = []
            for table in tables:
                columns = {column.get("num"): column.get("name") for column in table.get("columns", [])}
                for row in table.get("rows", []) or []:
                    if not self.include_career_row(row, context):
                        continue
                    values = ", ".join(
                        f"{self.display(columns.get(value.get('columnNum')))}: {self.display(value.get('value'))}"
                        for value in row.get("values", []) or []
                    )
                    season_lines.append(f"  {self.display(row.get('title'))}: {values}")
                for summary in table.get("summary", []) or []:
                    if context.get("competition_id") is not None or context.get("name"):
                        continue
                    values = ", ".join(
                        f"{self.display(columns.get(value.get('columnNum')))}: {self.display(value.get('value'))}"
                        for value in summary.get("values", []) or []
                    )
                    season_lines.append(f"  {self.display(summary.get('title'))}: {values}")
            if season_lines:
                has_rows = True
                lines.append(f"Temporada {self.display(season.get('name'))}")
                lines.extend(season_lines)
        return lines if has_rows else []

    def transfer_lines(self, athlete: dict[str, Any], competitor_lookup: dict[int, dict[str, Any]]) -> list[str]:
        transfers = athlete.get("transfers") or []
        if not transfers:
            return []
        lines = ["", "TRANSFERENCIAS", "-" * 72]
        for transfer in transfers:
            team = competitor_lookup.get(transfer.get("competitorId"), {})
            lines.append(
                f"{self.display(transfer.get('date'))} | {self.display(team.get('name') or transfer.get('competitorId'))} | "
                f"{self.display(transfer.get('transferTitle'))} | Activo: {self.display(transfer.get('active'))}"
            )
        return lines

    def trophy_lines(self, athlete: dict[str, Any], context: dict[str, Any]) -> list[str]:
        categories = (athlete.get("trophies") or {}).get("categories") or []
        if context.get("type") == "international":
            categories = [category for category in categories if self.normalize_text(category.get("name")) == "internacional"]
        if not categories:
            return []
        lines = ["", "TROFEOS", "-" * 72]
        for category in categories:
            trophies = [
                trophy for trophy in category.get("trophies", []) or [] if self.include_trophy(trophy, context)
            ]
            if not trophies:
                continue
            lines.append(self.display(category.get("name")))
            for trophy in trophies:
                lines.append(f"  {self.display(trophy.get('displayName') or trophy.get('name'))}: {self.display(trophy.get('count'))}")
        return lines if len(lines) > 3 else []

    def include_competition(self, competition_stats: dict[str, Any], competition_name: Any, context: dict[str, Any]) -> bool:
        if context.get("competition_id") is not None:
            return competition_stats.get("competitionId") == context["competition_id"]
        if context.get("type") == "international":
            return self.is_international_competition(competition_name)
        if context.get("name"):
            return self.normalize_text(context["name"]) in self.normalize_text(competition_name)
        return True

    def is_international_competition(self, competition_name: Any) -> bool:
        normalized = self.normalize_text(competition_name)
        keywords = [
            "mundial",
            "copa america",
            "finalissima",
            "euro",
            "nations league",
            "afcon",
            "copa africana",
            "copa asiatica",
            "amistoso internacional",
        ]
        club_keywords = ["concacaf copa de campeones", "champions league", "libertadores"]
        return any(keyword in normalized for keyword in keywords) and not any(
            keyword in normalized for keyword in club_keywords
        )

    def match_contains_team(self, item: dict[str, Any], team_name: str) -> bool:
        game = item.get("game") or {}
        home = (game.get("homeCompetitor") or {}).get("name")
        away = (game.get("awayCompetitor") or {}).get("name")
        needle = self.normalize_text(team_name)
        return needle in self.normalize_text(home) or needle in self.normalize_text(away)

    def include_career_row(self, row: dict[str, Any], context: dict[str, Any]) -> bool:
        if context.get("competition_id") is not None:
            return row.get("entityId") == context["competition_id"]
        if context.get("name"):
            return self.normalize_text(context["name"]) in self.normalize_text(row.get("title"))
        return True

    def include_trophy(self, trophy: dict[str, Any], context: dict[str, Any]) -> bool:
        if context.get("competition_id") is not None:
            return trophy.get("competitionId") == context["competition_id"]
        if context.get("type") == "international":
            return True
        if context.get("name"):
            name = self.normalize_text(trophy.get("name"))
            display_name = self.normalize_text(trophy.get("displayName"))
            needle = self.normalize_text(context["name"])
            return needle in name or needle in display_name
        return True

    def normalize_text(self, value: Any) -> str:
        if value is None:
            return ""
        text = str(value).lower()
        replacements = str.maketrans("áéíóúüñ", "aeiouun")
        return text.translate(replacements)

    def average(self, value: float | None, appearances: float | None, metric_name: str) -> float | None:
        if value is None or not appearances or self.is_already_average(metric_name) or metric_name == "Apariciones":
            return None
        return value / appearances

    def per_90(self, value: float | None, minutes: float | None, metric_name: str) -> float | None:
        if value is None or not minutes or self.is_already_average(metric_name) or metric_name in {"Apariciones", "Minutos jugados"}:
            return None
        return value / minutes * 90

    def is_already_average(self, metric_name: str) -> bool:
        lowered = metric_name.lower()
        return "por partido" in lowered or lowered in {"puntaje", "rating 365"}

    def numeric_value(self, value: Any) -> float | None:
        if isinstance(value, bool) or value is None:
            return None
        if isinstance(value, int | float):
            return float(value)
        if not isinstance(value, str):
            return None
        match = re.search(r"-?\d+(?:\.\d+)?", value.replace(",", ""))
        return float(match.group(0)) if match else None

    def display_number(self, value: float | None) -> str:
        if value is None:
            return "-"
        return self.format_number(value)

    def format_number(self, value: float) -> str:
        formatted = f"{value:.3f}".rstrip("0").rstrip(".")
        return formatted or "0"

    def display(self, value: Any) -> str:
        if value is None or value == "":
            return "-"
        return str(value)
