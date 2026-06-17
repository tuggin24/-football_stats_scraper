from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd


class StatsStorage:
    def __init__(self, processed_dir: Path, logger: logging.Logger) -> None:
        self.processed_dir = processed_dir
        self.logger = logger
        self.processed_dir.mkdir(parents=True, exist_ok=True)

    def save_json(self, records: list[dict[str, Any]], filename: str | None = None) -> Path:
        output_path = self.processed_dir / (filename or self.default_filename("json"))
        if output_path.suffix.lower() != ".json":
            output_path = output_path.with_suffix(".json")
        output_path.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
        self.logger.info("Saved JSON output: %s", output_path)
        return output_path

    def save_text(self, content: str, filename: str | None = None) -> Path:
        output_path = self.processed_dir / (filename or self.default_filename("txt"))
        if output_path.suffix.lower() != ".txt":
            output_path = output_path.with_suffix(".txt")
        output_path.write_text(content, encoding="utf-8")
        self.logger.info("Saved text output: %s", output_path)
        return output_path

    def save_csv(self, records: list[dict[str, Any]], filename: str | None = None) -> Path:
        output_path = self.processed_dir / (filename or self.default_filename("csv"))
        if output_path.suffix.lower() != ".csv":
            output_path = output_path.with_suffix(".csv")
        pd.DataFrame(records).to_csv(output_path, index=False, encoding="utf-8")
        self.logger.info("Saved CSV output: %s", output_path)
        return output_path

    def default_filename(self, extension: str) -> str:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"stats_{timestamp}.{extension}"
