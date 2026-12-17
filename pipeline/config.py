"""Paths, statutory constants and the human-confirmed source registry.

Nothing in this module is electoral *data*. The only numbers here are
constitutional facts (seat count, fixed election date) and they are derived or
cited, not assumed.
"""

from __future__ import annotations

import calendar
import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
VERIFIED_DIR = DATA_DIR / "verified"
RAW_DIR = DATA_DIR / "raw"
SOURCES_FILE = Path(__file__).resolve().parent / "sources.toml"

BASELINE_FILE = VERIFIED_DIR / "baseline_2023.json"
POLLS_FILE = VERIFIED_DIR / "polls.json"
PREDICTIONS_FILE = VERIFIED_DIR / "predictions.json"
# Optional, human-curated inputs (each entry must carry a source URL).
REGIONS_FILE = VERIFIED_DIR / "regions.json"
SEAT_CHANGES_FILE = VERIFIED_DIR / "seat_changes.json"

# Exit codes shared by the CLI scripts and the GitHub Actions workflow.
EXIT_UPDATED = 0
EXIT_ERROR = 1
EXIT_NO_VALID_DATA = 2
EXIT_NO_CHANGE = 10

# --- Statutory constants -----------------------------------------------------
# Constitution Act 1902 (NSW) s 24B: the Legislative Assembly has 93 members
# and general elections are held on the fourth Saturday in March every four
# years, unless adjusted for Easter. Because Easter Saturday falls on
# 27 March 2027, NSWEC lists the 2027 general election as Saturday 13 March 2027.
STATUTE_URL = "https://legislation.nsw.gov.au/view/html/inforce/current/act-1902-032"
TOTAL_SEATS = 93
MAJORITY_THRESHOLD = TOTAL_SEATS // 2 + 1  # 47


def fourth_saturday_of_march(year: int) -> date:
    saturdays = [
        d for d in calendar.Calendar().itermonthdates(year, 3)
        if d.month == 3 and d.weekday() == calendar.SATURDAY
    ]
    return saturdays[3]


TARGET_ELECTION_DATE = date(2027, 3, 13)
BASELINE_ELECTION_DATE = fourth_saturday_of_march(2023)
assert TARGET_ELECTION_DATE == date(2027, 3, 13), TARGET_ELECTION_DATE
assert BASELINE_ELECTION_DATE == date(2023, 3, 25), BASELINE_ELECTION_DATE


# --- Source registry -----------------------------------------------------------
class SourceNotConfirmedError(RuntimeError):
    """Raised when code tries to hit a source a human has not confirmed."""


@dataclass(frozen=True)
class SourceConfig:
    key: str
    raw: dict[str, Any]

    @property
    def url(self) -> str:
        return str(self.raw.get("url", "")).strip()

    @property
    def confirmed(self) -> bool:
        return self.raw.get("confirmed") is True

    def require_confirmed(self) -> None:
        if not self.confirmed:
            raise SourceNotConfirmedError(
                f"Source '{self.key}' is not confirmed. Set confirmed = true in "
                f"{SOURCES_FILE.relative_to(REPO_ROOT)} only after a human has verified the URL."
            )
        if not (self.url or self.raw.get("api_url")):
            raise SourceNotConfirmedError(f"Source '{self.key}' has no URL configured.")


def load_sources(path: Path = SOURCES_FILE) -> dict[str, Any]:
    with path.open("rb") as fh:
        return tomllib.load(fh)


def get_source(dotted_key: str, sources: dict[str, Any] | None = None) -> SourceConfig:
    node: Any = sources if sources is not None else load_sources()
    for part in dotted_key.split("."):
        if not isinstance(node, dict) or part not in node:
            raise KeyError(f"Source '{dotted_key}' not found in {SOURCES_FILE.name}")
        node = node[part]
    return SourceConfig(dotted_key, node)


def http_settings(sources: dict[str, Any] | None = None) -> tuple[str, float]:
    cfg = (sources if sources is not None else load_sources()).get("http", {})
    ua = str(cfg.get("user_agent", "")).strip()
    if not ua or "<" in ua:
        raise SourceNotConfirmedError(
            "Set [http].user_agent in pipeline/sources.toml to a real contact "
            "string before making network requests (Wikimedia and NSWEC etiquette)."
        )
    return ua, float(cfg.get("timeout_seconds", 60))


def repo_relative(path: Path) -> str:
    return path.resolve().relative_to(REPO_ROOT).as_posix()
