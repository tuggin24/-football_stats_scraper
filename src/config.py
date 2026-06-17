from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ScraperConfig:
    base_url: str = "https://www.365scores.com/es"
    api_base_url: str = "https://webws.365scores.com/web"
    project_root: Path = Path(__file__).resolve().parents[1]
    timeout_seconds: int = 30
    max_retries: int = 3
    retry_backoff_seconds: float = 1.5
    request_delay_seconds: float = 2.0
    user_agent: str = "football-stats-scraper/1.0 (+manual research; respectful scraping)"
    use_playwright_fallback: bool = True
    playwright_wait_ms: int = 5000
    app_type_id: int = 5
    lang_id: int = 14
    user_country_id: int = 109
    timezone_name: str = "America/Bogota"

    @property
    def raw_dir(self) -> Path:
        return self.project_root / "data" / "raw"

    @property
    def processed_dir(self) -> Path:
        return self.project_root / "data" / "processed"

    @property
    def log_dir(self) -> Path:
        return self.project_root / "logs"

    @property
    def headers(self) -> dict[str, str]:
        return {
            "User-Agent": self.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,application/json;q=0.8,*/*;q=0.7",
            "Accept-Language": "en-GB,en;q=0.9,es;q=0.8",
        }


METRIC_KEYWORDS = {
    "cards": ["card", "yellow", "red", "tarjeta", "amarilla", "roja"],
    "shots": ["shot", "shots", "disparo", "disparos"],
    "shots_on_target": ["shot on target", "shots on target", "on target", "al arco", "a puerta"],
    "fouls": ["foul", "fouls", "falta", "faltas"],
    "corners": ["corner", "corners", "saque de esquina", "tiro de esquina"],
    "goals": ["goal", "goals", "gol", "goles"],
    "averages": ["average", "avg", "per 90", "promedio", "media"],
}
