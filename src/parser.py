from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Any

import pandas as pd
from bs4 import BeautifulSoup

from .config import METRIC_KEYWORDS
from .scraper import ScrapeResult


class StatsParser:
    def __init__(self, logger: logging.Logger) -> None:
        self.logger = logger

    def parse(self, result: ScrapeResult) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []

        if result.tables:
            records.extend(self.parse_tables(result.tables))

        if result.embedded_json:
            records.extend(self.parse_embedded_json(result.embedded_json))

        if result.api_payloads and result.source_type == "365scores_api":
            records.extend(self.parse_365scores_stats(result.api_payloads))

        if result.api_payloads and result.source_type == "365scores_athlete_api":
            records.extend(self.parse_365scores_athlete_details(result.api_payloads))

        if not records and result.html:
            records.extend(self.parse_visible_text(result.html))

        self.logger.info("Parsed %s raw record(s)", len(records))
        return records

    def parse_365scores_athlete_details(self, payloads: list[dict]) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for payload in payloads:
            competition_lookup = {item.get("id"): item for item in payload.get("competitions", [])}
            competitor_lookup = {item.get("id"): item for item in payload.get("competitors", [])}
            for athlete in payload.get("athletes", []):
                for competition_stats in athlete.get("highlightStats", []):
                    competition_id = competition_stats.get("competitionId")
                    competitor_id = competition_stats.get("competitorId")
                    competition = competition_lookup.get(competition_id, {})
                    competitor = competitor_lookup.get(competitor_id, {})
                    for stat in competition_stats.get("stats", []):
                        records.append(
                            {
                                "_source": "365scores_athlete_api",
                                "player_id": athlete.get("id") or payload.get("_requested_athlete_id"),
                                "player_name": athlete.get("name"),
                                "player_short_name": athlete.get("shortName"),
                                "player_position": (athlete.get("formationPosition") or {}).get("name"),
                                "team_id": competitor_id,
                                "team_name": competitor.get("name"),
                                "competition_id": competition_id,
                                "competition_name": competition.get("name") or competition_stats.get("name"),
                                "season_num": competition_stats.get("seasonNum"),
                                "metric": stat.get("name"),
                                "metric_short_name": stat.get("shortName"),
                                "metric_type": stat.get("type"),
                                "category_id": stat.get("categoryId"),
                                "value": stat.get("value"),
                                "is_top": stat.get("isTop"),
                                "is_expanded": stat.get("isExpanded"),
                                "order": stat.get("order"),
                            }
                        )
        return records

    def parse_365scores_stats(self, payloads: list[dict]) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for payload in payloads:
            resolved_competitor = payload.get("_resolved_competitor", {})
            competition_lookup = {item.get("id"): item for item in payload.get("competitions", [])}
            for category in payload.get("stats", {}).get("athletesStats", []):
                competition = competition_lookup.get(category.get("competitionId"), {})
                for row in category.get("rows", []):
                    entity = row.get("entity", {})
                    primary_value = None
                    if row.get("stats"):
                        primary_value = row["stats"][0].get("value")
                    records.append(
                        {
                            "_source": "365scores_api",
                            "metric": category.get("name"),
                            "value": primary_value,
                            "position": row.get("position"),
                            "secondary_stat": row.get("secondaryStatName"),
                            "player_id": entity.get("id"),
                            "player_name": entity.get("name"),
                            "player_short_name": entity.get("shortName"),
                            "player_position": entity.get("positionName"),
                            "team_id": entity.get("competitorId") or resolved_competitor.get("id"),
                            "team_name": resolved_competitor.get("name"),
                            "competition_id": category.get("competitionId"),
                            "competition_name": competition.get("name"),
                            "raw_stats": row.get("stats", []),
                        }
                    )
        return records

    def parse_tables(self, tables: list[pd.DataFrame]) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for index, table in enumerate(tables):
            if table.empty:
                continue
            table = table.copy()
            table.columns = [str(column).strip() for column in table.columns]
            if not self.table_has_relevant_metric(table):
                continue
            for row in table.to_dict(orient="records"):
                row["_source"] = f"html_table_{index}"
                records.append(row)
        return records

    def parse_embedded_json(self, payloads: list[dict | list]) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        for payload in payloads:
            for item in self.walk_json(payload):
                if self.dict_has_relevant_metric(item):
                    item["_source"] = "embedded_json"
                    records.append(item)
        return records

    def parse_visible_text(self, html: str) -> list[dict[str, Any]]:
        soup = BeautifulSoup(html, "lxml")
        text = soup.get_text(" ", strip=True)
        if not text:
            return []
        # Fallback diagnostic record. Real structured extraction should come from tables, JSON, or DOM selectors.
        return [{"_source": "visible_text", "text_preview": text[:2000]}]

    def walk_json(self, value: Any) -> Iterable[dict[str, Any]]:
        if isinstance(value, dict):
            yield value
            for child in value.values():
                yield from self.walk_json(child)
        elif isinstance(value, list):
            for item in value:
                yield from self.walk_json(item)

    def table_has_relevant_metric(self, table: pd.DataFrame) -> bool:
        haystack = " ".join(str(column).lower() for column in table.columns)
        return self.text_has_metric(haystack)

    def dict_has_relevant_metric(self, item: dict[str, Any]) -> bool:
        haystack = " ".join(str(key).lower() for key in item.keys())
        return self.text_has_metric(haystack)

    def text_has_metric(self, text: str) -> bool:
        return any(keyword in text for keywords in METRIC_KEYWORDS.values() for keyword in keywords)
