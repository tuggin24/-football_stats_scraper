from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from urllib.robotparser import RobotFileParser

import pandas as pd
import requests
from bs4 import BeautifulSoup
from requests import Response, Session
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from .config import ScraperConfig


class ScraperError(RuntimeError):
    pass


@dataclass
class ScrapeResult:
    source_type: str
    url: str
    html: str | None = None
    tables: list[pd.DataFrame] | None = None
    embedded_json: list[dict | list] | None = None
    api_payloads: list[dict] | None = None
    metadata: dict | None = None
    raw_file: Path | None = None


class FootballStatsScraper:
    def __init__(self, config: ScraperConfig, logger: logging.Logger) -> None:
        self.config = config
        self.logger = logger
        self.session = Session()
        self.session.headers.update(config.headers)

    def validate_robots(self, url: str) -> bool:
        robots_url = self.robots_url_for(url)
        self.logger.info("Checking robots.txt: %s", robots_url)
        parser = RobotFileParser()
        try:
            parser.parse(self.fetch_robots_text(robots_url).splitlines())
        except Exception as exc:  # noqa: BLE001
            self.logger.warning("Could not read robots.txt: %s", exc)
            return False

        allowed = parser.can_fetch(self.config.user_agent, url)
        if not allowed:
            self.logger.error("robots.txt does not allow fetching: %s", url)
        return allowed

    def robots_url_for(self, url: str) -> str:
        parsed = urlparse(url)
        return f"{parsed.scheme}://{parsed.netloc}/robots.txt"

    @retry(
        retry=retry_if_exception_type((requests.RequestException, ScraperError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        reraise=True,
    )
    def fetch_robots_text(self, robots_url: str) -> str:
        response = self.session.get(robots_url, timeout=self.config.timeout_seconds)
        self.raise_for_block_or_error(response)
        return response.text

    def scrape(self, url: str | None = None) -> ScrapeResult:
        target_url = url or self.config.base_url
        if not self.validate_robots(target_url):
            raise ScraperError("Scraping stopped because robots.txt does not allow this URL or could not be validated.")

        self.logger.info("Fetching page with requests: %s", target_url)
        html = self.fetch_with_requests(target_url)
        raw_file = self.save_raw_text(html, target_url, "requests", "html")

        tables = self.extract_tables(html)
        embedded_json = self.extract_embedded_json(html)

        if tables or embedded_json or self.html_has_visible_stats(html):
            self.logger.info("Using requests response as data source")
            return ScrapeResult("requests", target_url, html, tables, embedded_json, None, None, raw_file)

        if not self.config.use_playwright_fallback:
            raise ScraperError("No useful data found in static HTML and Playwright fallback is disabled.")

        self.logger.info("Static HTML did not expose stats; trying Playwright fallback")
        html = self.fetch_with_playwright(target_url)
        raw_file = self.save_raw_text(html, target_url, "playwright", "html")
        tables = self.extract_tables(html)
        embedded_json = self.extract_embedded_json(html)
        return ScrapeResult("playwright", target_url, html, tables, embedded_json, None, None, raw_file)

    def scrape_365scores_stats(
        self,
        teams: list[str] | None = None,
        players: list[str] | None = None,
    ) -> ScrapeResult:
        if not self.validate_robots(self.config.base_url):
            raise ScraperError("Scraping stopped because robots.txt does not allow the 365scores base URL.")

        payloads: list[dict] = []
        seen_competitors: set[int] = set()

        for team in teams or []:
            competitor = self.find_365scores_competitor(team)
            if competitor and competitor["id"] not in seen_competitors:
                payloads.append(self.fetch_365scores_stats_for_competitor(competitor))
                seen_competitors.add(competitor["id"])

        for player in players or []:
            athlete = self.find_365scores_athlete(player)
            if not athlete:
                self.logger.warning("No athlete found for query: %s", player)
                continue
            competitor = self.find_365scores_competitor_by_id_or_name(
                athlete.get("clubId"), athlete.get("clubName")
            )
            if competitor and competitor["id"] not in seen_competitors:
                payloads.append(self.fetch_365scores_stats_for_competitor(competitor))
                seen_competitors.add(competitor["id"])

        if not payloads:
            raise ScraperError("No 365scores team/player could be resolved to a stats endpoint.")

        return ScrapeResult("365scores_api", self.config.api_base_url, api_payloads=payloads)

    def scrape_365scores_athlete_details(
        self,
        player_urls: list[str] | None = None,
        players: list[str] | None = None,
        competition_id: int | None = None,
    ) -> ScrapeResult:
        payloads: list[dict] = []
        seen_requests: set[tuple[int, int | None]] = set()

        for player_url in player_urls or []:
            if not self.validate_robots(player_url):
                raise ScraperError(f"Scraping stopped because robots.txt does not allow player URL: {player_url}")
            athlete_id, url_competition_id = self.parse_365scores_player_url(player_url)
            selected_competition_id = competition_id or url_competition_id
            request_key = (athlete_id, selected_competition_id)
            if request_key not in seen_requests:
                payloads.append(self.fetch_365scores_athlete_details(athlete_id, selected_competition_id))
                seen_requests.add(request_key)

        for player in players or []:
            if not self.validate_robots(self.config.base_url):
                raise ScraperError("Scraping stopped because robots.txt does not allow the 365scores base URL.")
            athlete = self.find_365scores_athlete(player)
            if not athlete:
                self.logger.warning("No athlete found for query: %s", player)
                continue
            athlete_id = athlete.get("id")
            if not athlete_id:
                continue
            request_key = (athlete_id, competition_id)
            if request_key not in seen_requests:
                payloads.append(self.fetch_365scores_athlete_details(athlete_id, competition_id))
                seen_requests.add(request_key)

        if not payloads:
            raise ScraperError("No 365scores athlete details could be resolved.")

        return ScrapeResult("365scores_athlete_api", self.config.api_base_url, api_payloads=payloads)

    def scrape_365scores_competitor_last_matches(self, query: str, limit: int = 10) -> ScrapeResult:
        if not self.validate_robots(self.config.base_url):
            raise ScraperError("Scraping stopped because robots.txt does not allow the 365scores base URL.")

        competitor = self.find_365scores_competitor(query)
        if not competitor:
            raise ScraperError(f"No football team or national team found for query: {query}")

        payload = self.fetch_365scores_games_for_competitor(competitor, limit)
        return ScrapeResult(
            "365scores_competitor_games_api",
            self.config.api_base_url,
            api_payloads=[payload],
            metadata={"resolved_competitor": competitor, "limit": limit},
        )

    def parse_365scores_player_url(self, player_url: str) -> tuple[int, int | None]:
        parsed = urlparse(player_url)
        slug = parsed.path.rstrip("/").split("/")[-1]
        if "-" not in slug:
            raise ScraperError(f"Could not extract athlete ID from player URL: {player_url}")
        try:
            athlete_id = int(slug.rsplit("-", 1)[-1])
        except ValueError as exc:
            raise ScraperError(f"Could not extract athlete ID from player URL: {player_url}") from exc

        competition_value = parse_qs(parsed.fragment).get("competitionId", [None])[0]
        competition_id = int(competition_value) if competition_value else None
        return athlete_id, competition_id

    def common_365scores_params(self) -> dict[str, str | int]:
        return {
            "appTypeId": self.config.app_type_id,
            "langId": self.config.lang_id,
            "timezoneName": self.config.timezone_name,
            "userCountryId": self.config.user_country_id,
        }

    def find_365scores_competitor(self, query: str) -> dict | None:
        data = self.fetch_365scores_search(query)
        competitors = [item for item in data.get("competitors", []) if item.get("sportId") == 1]
        if not competitors:
            self.logger.warning("No football competitor found for query: %s", query)
            return None
        return competitors[0]

    def find_365scores_athlete(self, query: str) -> dict | None:
        data = self.fetch_365scores_search(query)
        athletes = [item for item in data.get("athletes", []) if item.get("sportId") == 1]
        return athletes[0] if athletes else None

    def find_365scores_competitor_by_id_or_name(self, club_id: int | None, club_name: str | None) -> dict | None:
        if club_name:
            for competitor in self.fetch_365scores_search(club_name).get("competitors", []):
                if competitor.get("sportId") == 1 and (club_id is None or competitor.get("id") == club_id):
                    return competitor
        return None

    def fetch_365scores_search(self, query: str) -> dict:
        params = self.common_365scores_params() | {"query": query}
        return self.fetch_api_json(f"{self.config.api_base_url}/search/", params)

    def fetch_365scores_stats_for_competitor(self, competitor: dict) -> dict:
        competition_id = competitor.get("mainCompetitionId")
        competitor_id = competitor.get("id")
        if not competition_id or not competitor_id:
            raise ScraperError(f"Competitor lacks stats identifiers: {competitor}")

        params = self.common_365scores_params() | {
            "competitions": competition_id,
            "competitors": competitor_id,
            "withSeasons": "true",
        }
        payload = self.fetch_api_json(f"{self.config.api_base_url}/stats/", params)
        payload["_resolved_competitor"] = competitor
        self.save_raw_text(json.dumps(payload, ensure_ascii=False), self.config.api_base_url, "365scores_stats", "json")
        return payload

    def fetch_365scores_athlete_details(self, athlete_id: int, competition_id: int | None = None) -> dict:
        params = self.common_365scores_params() | {
            "athletes": athlete_id,
            "fullDetails": "true",
            "topBookmaker": 4,
        }
        if competition_id is not None:
            params["competitionId"] = competition_id

        payload = self.fetch_api_json(f"{self.config.api_base_url}/athletes/", params)
        payload["_requested_athlete_id"] = athlete_id
        payload["_requested_competition_id"] = competition_id
        self.save_raw_text(
            json.dumps(payload, ensure_ascii=False),
            self.config.api_base_url,
            "365scores_athlete",
            "json",
        )
        return payload

    def fetch_365scores_games_for_competitor(self, competitor: dict, limit: int = 10) -> dict:
        end_date = datetime.now().date()
        start_date = end_date - timedelta(days=1095)
        params = self.common_365scores_params() | {
            "competitors": competitor["id"],
            "startDate": start_date.isoformat(),
            "endDate": end_date.isoformat(),
        }
        payload = self.fetch_api_json(f"{self.config.api_base_url}/games/results/", params)
        payload["_resolved_competitor"] = competitor
        payload["_requested_limit"] = limit
        self.enrich_games_with_stats(payload, min(limit, 10))
        self.save_raw_text(
            json.dumps(payload, ensure_ascii=False),
            self.config.api_base_url,
            "365scores_games",
            "json",
        )
        return payload

    def enrich_games_with_stats(self, payload: dict, limit: int) -> None:
        enriched = 0
        for game in payload.get("games", []) or []:
            if enriched >= limit:
                break
            if game.get("statusGroup") != 4 or not game.get("hasStats") or not game.get("id"):
                continue
            try:
                game["_stats_payload"] = self.fetch_365scores_game_stats(game["id"])
            except Exception as exc:  # noqa: BLE001
                self.logger.warning("Could not fetch game stats for game %s: %s", game.get("id"), exc)
                continue
            enriched += 1

    def fetch_365scores_game_stats(self, game_id: int) -> dict:
        params = self.common_365scores_params() | {"games": game_id}
        return self.fetch_api_json(f"{self.config.api_base_url}/game/stats/", params)

    @retry(
        retry=retry_if_exception_type((requests.RequestException, ScraperError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        reraise=True,
    )
    def fetch_api_json(self, url: str, params: dict[str, str | int]) -> dict:
        time.sleep(self.config.request_delay_seconds)
        response = self.session.get(url, params=params, timeout=self.config.timeout_seconds)
        self.raise_for_block_or_error(response)
        return response.json()

    @retry(
        retry=retry_if_exception_type((requests.RequestException, ScraperError)),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        reraise=True,
    )
    def fetch_with_requests(self, url: str) -> str:
        time.sleep(self.config.request_delay_seconds)
        response = self.session.get(url, timeout=self.config.timeout_seconds)
        self.raise_for_block_or_error(response)
        return response.text

    def raise_for_block_or_error(self, response: Response) -> None:
        if response.status_code in {401, 403, 429}:
            raise ScraperError(f"Request blocked or rate-limited with status {response.status_code}. Stopping.")
        response.raise_for_status()

    @retry(
        retry=retry_if_exception_type(ScraperError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        reraise=True,
    )
    def fetch_with_playwright(self, url: str) -> str:
        try:
            from playwright.sync_api import Error as PlaywrightError
            from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise ScraperError("Playwright is not installed. Run: pip install -r requirements.txt") from exc

        time.sleep(self.config.request_delay_seconds)
        browser = None
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                page = browser.new_page(user_agent=self.config.user_agent)
                page.goto(url, wait_until="domcontentloaded", timeout=self.config.timeout_seconds * 1000)
                page.wait_for_timeout(self.config.playwright_wait_ms)
                html = page.content()
                return html
        except PlaywrightTimeoutError as exc:
            raise ScraperError(f"Playwright timed out while loading {url}") from exc
        except PlaywrightError as exc:
            raise ScraperError(f"Playwright failed while loading {url}: {exc}") from exc
        finally:
            if browser is not None:
                try:
                    browser.close()
                except Exception:  # noqa: BLE001
                    self.logger.debug("Browser close failed after Playwright error", exc_info=True)

    def extract_tables(self, html: str) -> list[pd.DataFrame]:
        try:
            tables = pd.read_html(StringIO(html))
        except (ValueError, OSError, FileNotFoundError, ImportError) as exc:
            self.logger.info("No readable HTML tables found: %s", exc)
            return []
        self.logger.info("Found %s HTML table(s)", len(tables))
        return tables

    def extract_embedded_json(self, html: str) -> list[dict | list]:
        soup = BeautifulSoup(html, "lxml")
        payloads: list[dict | list] = []
        for script in soup.find_all("script"):
            text = script.string or script.get_text(strip=True)
            if not text:
                continue
            stripped = text.strip()
            if not (stripped.startswith("{") or stripped.startswith("[")):
                continue
            try:
                parsed = json.loads(stripped)
            except json.JSONDecodeError:
                continue
            payloads.append(parsed)
        self.logger.info("Found %s embedded JSON payload(s)", len(payloads))
        return payloads

    def html_has_visible_stats(self, html: str) -> bool:
        text = BeautifulSoup(html, "lxml").get_text(" ", strip=True).lower()
        keywords = ["goal", "shot", "foul", "corner", "card", "average"]
        return sum(keyword in text for keyword in keywords) >= 2

    def save_raw_text(self, content: str, url: str, source: str, extension: str) -> Path:
        self.config.raw_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        host = urlparse(url).netloc.replace(".", "_")
        path = self.config.raw_dir / f"{timestamp}_{host}_{source}.{extension}"
        path.write_text(content, encoding="utf-8")
        self.logger.info("Saved raw response: %s", path)
        return path
