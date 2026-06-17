from __future__ import annotations

import argparse
import sys

from src.cleaner import StatsCleaner
from src.config import ScraperConfig
from src.logger import configure_logging
from src.parser import StatsParser
from src.query_interpreter import NaturalQueryInterpreter, QueryInterpreterError
from src.reporter import CompetitorMatchesTextReporter, PlayerTextReporter
from src.scraper import FootballStatsScraper, ScraperError
from src.storage import StatsStorage


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Scrape football statistics from Opta Player Stats in a respectful, manual workflow."
    )
    parser.add_argument("--url", default=None, help="Optional page URL. Defaults to the configured Opta soccer page.")
    parser.add_argument(
        "--ask",
        default=None,
        help="Natural-language request, e.g. --ask \"datos de messi en la seleccion argentina\" or --ask \"ultimos 10 partidos de portugal\".",
    )
    parser.add_argument(
        "--player-url",
        nargs="*",
        default=None,
        help="365scores player profile URL(s), e.g. --player-url \"https://www.365scores.com/es/football/player/christian-eriksen-1661#competitionId=25\"",
    )
    parser.add_argument(
        "--competition-id",
        type=int,
        default=None,
        help="Optional 365scores competition ID for player detail stats, e.g. --competition-id 25.",
    )
    parser.add_argument("--players", nargs="*", default=None, help="Player names to filter, e.g. --players \"Lionel Messi\"")
    parser.add_argument("--teams", nargs="*", default=None, help="Team names to filter, e.g. --teams \"Barcelona\"")
    parser.add_argument("--output", default=None, help="Output filename inside data/processed.")
    parser.add_argument(
        "--report-format",
        choices=["json", "txt"],
        default="json",
        help="Output format. TXT is available for detailed player reports only.",
    )
    parser.add_argument(
        "--no-playwright",
        action="store_true",
        help="Disable Playwright fallback and only use requests/pandas/embedded JSON.",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    config = ScraperConfig(use_playwright_fallback=not args.no_playwright)
    logger = configure_logging(config.log_dir)

    logger.info("Starting manual scraping run")
    scraper = FootballStatsScraper(config, logger)
    parser = StatsParser(logger)
    cleaner = StatsCleaner(logger)
    storage = StatsStorage(config.processed_dir, logger)

    try:
        if args.ask:
            try:
                natural_query = NaturalQueryInterpreter().parse(args.ask)
            except QueryInterpreterError as exc:
                raise ScraperError(str(exc)) from exc
            if natural_query.intent != "player_report" or not natural_query.player:
                if natural_query.intent != "last_matches" or not natural_query.team:
                    raise ScraperError("No pude resolver la consulta natural.")
                scrape_result = scraper.scrape_365scores_competitor_last_matches(
                    natural_query.team,
                    natural_query.limit or 10,
                )
                report = CompetitorMatchesTextReporter().build(
                    scrape_result.api_payloads or [],
                    natural_query.limit or 10,
                )
            else:
                scrape_result = scraper.scrape_365scores_athlete_details(
                    players=[natural_query.player],
                    competition_id=natural_query.competition_id,
                )
                report = PlayerTextReporter().build(scrape_result.api_payloads or [], natural_query.report_context())
            output_path = storage.save_text(report, args.output)
            cleaned_records = []
        elif args.player_url or (args.players and args.competition_id):
            scrape_result = scraper.scrape_365scores_athlete_details(
                player_urls=args.player_url,
                players=args.players,
                competition_id=args.competition_id,
            )
        elif args.url is None and (args.teams or args.players):
            scrape_result = scraper.scrape_365scores_stats(teams=args.teams, players=args.players)
        else:
            scrape_result = scraper.scrape(args.url)

        if args.ask:
            pass
        elif args.report_format == "txt":
            if scrape_result.source_type != "365scores_athlete_api" or not scrape_result.api_payloads:
                raise ScraperError("TXT reports are only available for detailed player mode. Use --players with --competition-id or --player-url.")
            report = PlayerTextReporter().build(scrape_result.api_payloads)
            output_path = storage.save_text(report, args.output)
            cleaned_records = []
        else:
            raw_records = parser.parse(scrape_result)
            cleaned_records = cleaner.clean(raw_records, players=args.players, teams=args.teams)
            output_path = storage.save_json(cleaned_records, args.output)
    except ScraperError as exc:
        logger.error("Scraping stopped: %s", exc)
        return 1
    except Exception as exc:  # noqa: BLE001
        logger.exception("Unexpected error: %s", exc)
        return 1

    logger.info("Finished. Output saved: %s", output_path)
    if args.ask:
        print(f"Reporte TXT generado desde consulta natural: {output_path}")
    elif args.report_format == "txt":
        print(f"Reporte TXT generado: {output_path}")
    else:
        print(f"JSON generado: {output_path}")
        print(f"Registros guardados: {len(cleaned_records)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
