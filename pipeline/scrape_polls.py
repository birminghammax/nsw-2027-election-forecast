"""Scrape real NSW state voting-intention polls (2023 election onward).

Source: the Wikipedia compilation page configured in ``pipeline/sources.toml``,
fetched through the official MediaWiki API and pinned to an exact revision id.
Wikipedia is treated purely as an index: a row is accepted only if it carries
the pollster's / publisher's original citation URL, a pollster name, exact
fieldwork dates, an exact sample size, ALP and Coalition primary votes and a
complete two-party-preferred pair. Everything else is rejected and reported.

Behaviour:
  * zero valid rows parsed      -> exit 2, verified file untouched (loud failure)
  * valid rows, none new        -> exit 10, verified file untouched
  * new verified polls appended -> exit 0, raw snapshot + polls.json written
Existing verified polls are never deleted or silently overwritten; a scraped
row that contradicts an existing poll is reported as a conflict for human review.

Usage::

    python -m pipeline.scrape_polls [--dry-run] [--report out.json] [--from-file snapshot.json]
"""

from __future__ import annotations

import argparse
import copy
import json
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

from bs4 import BeautifulSoup, Tag
from pydantic import ValidationError

from .config import (
    EXIT_ERROR,
    EXIT_NO_CHANGE,
    EXIT_NO_VALID_DATA,
    EXIT_UPDATED,
    POLLS_FILE,
    get_source,
    load_sources,
    repo_relative,
)
from .net import fetch
from .parties import poll_header_party
from .provenance import PipelineError, git_commit, pipeline_version, raw_target, save_raw, utc_now, write_json_atomic
from .schemas import (
    SCHEMA_VERSION,
    AggregatorRef,
    Party,
    Poll,
    PollsFile,
    Provenance,
    SourceRecord,
    compute_poll_id,
    pollster_key,
)

RAW_DATASET = "polls/wikipedia"
_AGGREGATOR_HOSTS = ("wikipedia.org", "wikimedia.org", "wikiwand.com")

# =============================================================================
# Text parsing helpers
# =============================================================================
_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
_DASH = re.compile(r"\s*[\u2010-\u2015\-]\s*")
_SINGLE_DATE = re.compile(r"(\d{1,2})\s+([A-Za-z]+)\.?\s+(\d{4})")
_RANGE_DATE = re.compile(
    r"(\d{1,2})(?:\s+([A-Za-z]+)\.?)?(?:\s+(\d{4}))?\u2013(\d{1,2})\s+([A-Za-z]+)\.?\s+(\d{4})")
_PCT = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%?")
_SAMPLE = re.compile(r"\d{1,3}(?:,\d{3})+|\d+")


def _month(token: str) -> int:
    key = token[:3].lower()
    if key not in _MONTHS or (len(token) > 3 and not _full_month_ok(token)):
        raise ValueError(f"unknown month '{token}'")
    return _MONTHS[key]


def _full_month_ok(token: str) -> bool:
    names = ["january", "february", "march", "april", "may", "june", "july", "august",
             "september", "sept", "october", "november", "december"]
    return token.lower() in names


def parse_fieldwork(text: str) -> tuple[date, date]:
    """Parse day-precision fieldwork dates. Month-only dates are rejected."""
    t = _DASH.sub("\u2013", " ".join(text.split()))
    if m := _SINGLE_DATE.fullmatch(t):
        d = date(int(m[3]), _month(m[2]), int(m[1]))
        return d, d
    if m := _RANGE_DATE.fullmatch(t):
        end = date(int(m[6]), _month(m[5]), int(m[4]))
        start_month = _month(m[2]) if m[2] else end.month
        start_year = int(m[3]) if m[3] else end.year
        start = date(start_year, start_month, int(m[1]))
        if not m[3] and start > end:  # e.g. "28 Dec – 3 Jan 2027"
            start = date(start_year - 1, start_month, int(m[1]))
        return start, end
    raise ValueError(f"fieldwork dates '{text}' are not day-precision")


def parse_pct(text: str) -> float | None:
    m = _PCT.fullmatch(text.strip())
    return float(m[1]) if m else None


def parse_sample(text: str) -> int:
    t = text.strip()
    if not _SAMPLE.fullmatch(t):
        raise ValueError(f"sample size '{text}' is not an exact count")
    return int(t.replace(",", ""))


def clean_text(tag: Tag) -> str:
    clone = copy.copy(tag)
    for el in clone.find_all(["sup", "style", "script"]):
        if el.name != "sup" or "reference" in (el.get("class") or []):
            el.decompose()
    for el in clone.find_all(style=re.compile(r"display\s*:\s*none")):
        el.decompose()
    return " ".join(clone.get_text(" ", strip=True).replace("\u00a0", " ").split())


def _is_aggregator(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in _AGGREGATOR_HOSTS)


# =============================================================================
# Wikitable -> grid
# =============================================================================
@dataclass(frozen=True)
class GridCell:
    tag: Tag
    text: str


@dataclass(frozen=True)
class Layout:
    date_col: int
    pollster_col: int
    sample_col: int | None
    primary: dict[Party, int]
    tpp: dict[Party, int]


def _span(tag: Tag, attr: str) -> int:
    m = re.match(r"\s*(\d+)", str(tag.get(attr, "1")))
    return max(1, int(m[1])) if m else 1


def build_grid(table: Tag) -> tuple[list[Tag], list[list[GridCell | None]]]:
    rows = [tr for tr in table.find_all("tr") if tr.find_parent("table") is table]
    occupied: dict[tuple[int, int], GridCell] = {}
    width = 0
    for r, tr in enumerate(rows):
        c = 0
        for tag in tr.find_all(["th", "td"], recursive=False):
            while (r, c) in occupied:
                c += 1
            cell = GridCell(tag, clean_text(tag))
            rs, cs = _span(tag, "rowspan"), _span(tag, "colspan")
            for dr in range(rs):
                for dc in range(cs):
                    occupied[(r + dr, c + dc)] = cell
            c += cs
            width = max(width, c)
    return rows, [[occupied.get((r, c)) for c in range(width)] for r in range(len(rows))]


def header_row_count(rows: list[Tag]) -> int:
    n = 0
    for tr in rows:
        if tr.find("td", recursive=False) is not None:
            break
        n += 1
    return n


def classify(grid: list[list[GridCell | None]], n_header: int) -> Layout | None:
    width = len(grid[0]) if grid else 0
    labels: list[list[str]] = []
    for c in range(width):
        parts: list[str] = []
        for r in range(n_header):
            cell = grid[r][c]
            if cell and cell.text and (not parts or parts[-1] != cell.text):
                parts.append(cell.text)
        labels.append(parts)

    def find(pattern: str) -> int | None:
        rx = re.compile(pattern, re.I)
        return next((c for c, parts in enumerate(labels) if any(rx.search(p) for p in parts)), None)

    date_col = find(r"\bdate|fieldwork")
    pollster_col = find(r"\b(firm|pollster|brand|organi[sz]ation)\b")
    sample_col = find(r"\bsample")
    primary: dict[Party, int] = {}
    tpp: dict[Party, int] = {}
    unlabelled: list[tuple[Party, int]] = []
    for c, parts in enumerate(labels):
        party = poll_header_party(parts[-1]) if parts else None
        if party is None:
            continue
        group = " ".join(parts[:-1]).lower()
        if re.search(r"2pp|tpp|two[\s\-]party", group):
            tpp.setdefault(party, c)
        elif re.search(r"primary|first[\s\-]pref", group):
            primary.setdefault(party, c)
        else:
            unlabelled.append((party, c))
    if not primary and not tpp:
        for party, c in unlabelled:
            (tpp if party in primary else primary).setdefault(party, c)
    if date_col is None or pollster_col is None or Party.ALP not in tpp:
        return None
    return Layout(date_col, pollster_col, sample_col, primary, tpp)


def citation_urls(tags: list[Tag], soup: BeautifulSoup) -> list[str]:
    urls: list[str] = []
    for tag in tags:
        for a in tag.select('sup.reference a[href^="#"]'):
            note = soup.find(id=a["href"][1:])
            if note is None:
                continue
            ref = note.find(class_="reference-text") or note
            for link in ref.find_all("a", class_="external", href=True):
                href = link["href"]
                href = "https:" + href if href.startswith("//") else href
                if not _is_aggregator(href) and href not in urls:
                    urls.append(href)
    # Prefer original publications over archive copies as the primary citation.
    return sorted(urls, key=lambda u: "archive.org" in u or "archive.ph" in u)


# =============================================================================
# Row -> Poll
# =============================================================================
@dataclass
class ScrapeResult:
    accepted: list[Poll]
    rejected: list[dict[str, Any]]
    tables_used: list[int]


def parse_polls(html: str, source_id: str, first_seen_at: datetime) -> ScrapeResult:
    soup = BeautifulSoup(html, "html.parser")
    accepted: list[Poll] = []
    rejected: list[dict[str, Any]] = []
    tables_used: list[int] = []
    for t_idx, table in enumerate(soup.select("table.wikitable")):
        rows, grid = build_grid(table)
        n_header = header_row_count(rows)
        layout = classify(grid, n_header) if n_header else None
        if layout is None:
            continue
        tables_used.append(t_idx)
        for r in range(n_header, len(rows)):
            if rows[r].find("td", recursive=False) is None:
                continue
            cells = grid[r]
            raw = [c.text if c else "" for c in cells]

            def text(col: int | None) -> str:
                cell = cells[col] if col is not None and col < len(cells) else None
                return cell.text if cell else ""

            def reject(reason: str) -> None:
                rejected.append({"table_index": t_idx, "row_index": r, "reason": reason, "cells": raw})

            d_cell, p_cell = cells[layout.date_col], cells[layout.pollster_col]
            if d_cell is not None and p_cell is not None and d_cell.tag is p_cell.tag:
                reject("merged annotation row")
                continue
            try:
                start, end = parse_fieldwork(text(layout.date_col))
                if layout.sample_col is None:
                    raise ValueError("table has no sample-size column")
                sample = parse_sample(text(layout.sample_col))
            except ValueError as exc:
                reject(str(exc))
                continue

            primary = {p: v for p, c in layout.primary.items() if (v := parse_pct(text(c))) is not None}
            derived = False
            if Party.COALITION not in primary and Party.LIB in primary and Party.NAT in primary:
                primary[Party.COALITION] = round(primary[Party.LIB] + primary[Party.NAT], 2)
                derived = True
            tpp_alp = parse_pct(text(layout.tpp.get(Party.ALP)))
            tpp_coal = parse_pct(text(layout.tpp.get(Party.COALITION)))
            if tpp_alp is None or tpp_coal is None:
                reject("incomplete two-party-preferred pair")
                continue
            tags = list({id(c.tag): c.tag for c in cells if c is not None}.values())
            urls = citation_urls(tags, soup)
            if not urls:
                reject("no original source citation on row")
                continue
            pollster = text(layout.pollster_col)
            try:
                accepted.append(Poll(
                    poll_id=compute_poll_id(pollster, start, end, tpp_alp, tpp_coal),
                    pollster=pollster,
                    fieldwork_start=start,
                    fieldwork_end=end,
                    sample_size=sample,
                    primary=primary,
                    coalition_primary_derived=derived,
                    tpp_alp=tpp_alp,
                    tpp_coalition=tpp_coal,
                    source_url=urls[0],
                    additional_source_urls=urls[1:],
                    aggregator=AggregatorRef(source_id=source_id, table_index=t_idx, row_index=r),
                    first_seen_at=first_seen_at,
                ))
            except ValidationError as exc:
                reject("schema: " + "; ".join(e["msg"] for e in exc.errors()))
    return ScrapeResult(accepted, rejected, tables_used)


# =============================================================================
# Acquisition + merge
# =============================================================================
def load_snapshot(args: argparse.Namespace, sources: dict[str, Any]) -> tuple[bytes, dict[str, Any], str, int]:
    cfg = get_source("polls.wikipedia", sources)
    title = str(cfg.raw["page_title"])
    if args.from_file:
        data = Path(args.from_file).read_bytes()
        meta = dict(acquisition="operator_file", retrieved_at=utc_now(), http_status=None)
    else:
        result = fetch(cfg, str(cfg.raw["api_url"]), params={
            "action": "parse", "page": title, "prop": "text|revid", "format": "json",
            "formatversion": "2", "redirects": "1", "disableeditsection": "1", "disablelimitreport": "1",
        })
        data = result.content
        meta = dict(acquisition="http", retrieved_at=result.retrieved_at, http_status=result.status)
    payload = json.loads(data)
    if "error" in payload:
        raise PipelineError(f"MediaWiki API error: {payload['error']}")
    parsed = payload.get("parse") or {}
    html, revid = parsed.get("text"), parsed.get("revid")
    if not isinstance(html, str) or not isinstance(revid, int):
        raise PipelineError("MediaWiki response lacks page text or revision id")
    return data, meta, html, revid


def merge(existing: PollsFile | None, scraped: list[Poll]) -> tuple[list[Poll], list[dict[str, Any]]]:
    known_ids = {p.poll_id for p in existing.polls} if existing else set()
    by_key = {(pollster_key(p.pollster), p.fieldwork_start, p.fieldwork_end): p for p in existing.polls} if existing else {}
    new: dict[str, Poll] = {}
    conflicts: list[dict[str, Any]] = []
    for p in scraped:
        if p.poll_id in known_ids or p.poll_id in new:
            continue
        key = (pollster_key(p.pollster), p.fieldwork_start, p.fieldwork_end)
        if key in by_key:
            conflicts.append({"existing_poll_id": by_key[key].poll_id, "scraped": p.model_dump(mode="json")})
            continue
        new[p.poll_id] = p
    return list(new.values()), conflicts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="parse and report, write nothing")
    parser.add_argument("--report", type=Path, help="write a JSON scrape report (accepted/rejected/conflicts)")
    parser.add_argument("--from-file", help="parse a saved MediaWiki API JSON response instead of fetching")
    args = parser.parse_args(argv)

    sources = load_sources()
    cfg = get_source("polls.wikipedia", sources)
    data, meta, html, revid = load_snapshot(args, sources)
    raw_path, digest = raw_target(data, RAW_DATASET, meta["retrieved_at"], "json")
    source_id = f"wikipedia.rev{revid}.{digest[:12]}"
    title = str(cfg.raw["page_title"])
    record = SourceRecord(
        source_id=source_id,
        description=cfg.raw["description"] + " (MediaWiki API action=parse snapshot)",
        publisher=cfg.raw["publisher"],
        url=f"https://en.wikipedia.org/w/index.php?title={quote(title.replace(' ', '_'))}&oldid={revid}",
        sha256=digest,
        raw_path=repo_relative(raw_path),
        revision_id=revid,
        **meta,
    )

    result = parse_polls(html, source_id, meta["retrieved_at"])
    existing = PollsFile.model_validate_json(POLLS_FILE.read_text(encoding="utf-8")) if POLLS_FILE.exists() else None
    new, conflicts = merge(existing, result.accepted)

    report = {
        "revision_id": revid, "snapshot_sha256": digest, "tables_used": result.tables_used,
        "accepted": len(result.accepted), "rejected": result.rejected, "conflicts": conflicts,
        "new_poll_ids": [p.poll_id for p in new],
    }
    if args.report:
        args.report.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(f"revision {revid}: {len(result.accepted)} valid rows, {len(result.rejected)} rejected, "
          f"{len(conflicts)} conflicts, {len(new)} new")
    for c in conflicts:
        print(f"::warning::scraped row conflicts with verified poll {c['existing_poll_id']}; kept existing")

    if not result.accepted:
        print("ERROR: no valid poll rows parsed; page structure may have changed. Verified data preserved.",
              file=sys.stderr)
        return EXIT_NO_VALID_DATA
    if not new:
        print("no new verified polls; polls.json unchanged")
        return EXIT_NO_CHANGE
    if args.dry_run:
        return EXIT_UPDATED

    polls = sorted([*(existing.polls if existing else []), *new], key=lambda p: (p.fieldwork_end, p.poll_id))
    referenced = {p.aggregator.source_id for p in polls}
    prior = [s for s in (existing.provenance.sources if existing else []) if s.source_id in referenced]
    out = PollsFile(
        schema_version=SCHEMA_VERSION,
        polls=polls,
        provenance=Provenance(
            generated_at=utc_now(), generator="pipeline.scrape_polls", pipeline_version=pipeline_version(),
            git_commit=git_commit(), sources=[*prior, record],
        ),
    )
    save_raw(data, RAW_DATASET, meta["retrieved_at"], "json")
    write_json_atomic(POLLS_FILE, out)
    print(f"wrote {POLLS_FILE} ({len(polls)} polls)")
    return EXIT_UPDATED


if __name__ == "__main__":
    try:
        sys.exit(main())
    except PipelineError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(EXIT_ERROR)
