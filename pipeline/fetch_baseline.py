"""Download and parse the official 2023 NSWEC Legislative Assembly results.

Produces ``data/verified/baseline_2023.json`` (93 seats: primary votes and the
final two-candidate-preferred count) with full source provenance.

Usage (from the repository root)::

    # 1. Print the real column headers of the configured files (no write):
    python -m pipeline.fetch_baseline --inspect
    # 2. After copying header names into pipeline/sources.toml:
    python -m pipeline.fetch_baseline
    # Or parse files you downloaded yourself from the URL in sources.toml:
    python -m pipeline.fetch_baseline --from-file first_preferences=path/to/fp.csv \
        --from-file two_candidate_preferred=path/to/tcp.csv

Network requests are only made for sources marked ``confirmed = true``.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .config import (
    BASELINE_ELECTION_DATE,
    BASELINE_FILE,
    EXIT_ERROR,
    EXIT_NO_CHANGE,
    EXIT_UPDATED,
    TOTAL_SEATS,
    SourceConfig,
    get_source,
    load_sources,
)
from .net import fetch
from .parties import candidate_party
from .config import repo_relative
from .provenance import PipelineError, git_commit, pipeline_version, raw_target, save_raw, utc_now, write_json_atomic
from .schemas import (
    SCHEMA_VERSION,
    Baseline2023,
    CandidateResult,
    Party,
    PartyTotal,
    Provenance,
    SeatBaseline,
    SourceRecord,
    StatewideTpp,
    COALITION_MEMBERS,
)

DATASETS = ("first_preferences", "two_candidate_preferred")
REQUIRED_COLUMNS = ("district", "candidate", "party", "votes")
NON_CANDIDATE_ROW = re.compile(r"^(exhausted|informal|formal|total.*|enrolment|enrollment)$", re.I)


@dataclass(frozen=True)
class Row:
    district: str
    candidate: str
    party_raw: str
    votes: int


@dataclass(frozen=True)
class Acquired:
    key: str
    data: bytes
    record_kwargs: dict[str, Any]


# ---------------------------------------------------------------------------
# Acquisition
# ---------------------------------------------------------------------------
def acquire(key: str, cfg: SourceConfig, from_file: Path | None, inspect_only: bool = False) -> Acquired:
    if not cfg.url:
        raise PipelineError(
            f"[baseline.{key}].url is empty. Even operator-supplied files must cite the "
            "official NSWEC URL they were downloaded from."
        )
    if from_file is not None:
        data = from_file.read_bytes()
        if not data:
            raise PipelineError(f"{from_file} is empty")
        return Acquired(key, data, dict(acquisition="operator_file", retrieved_at=utc_now(), http_status=None))
    if str(cfg.raw.get("format", "")).lower() == "nswec_vtr_dop":
        return _acquire_nswec_vtr_dop(key, cfg, inspect_only=inspect_only)
    result = fetch(cfg, cfg.url)
    return Acquired(
        key, result.content, dict(acquisition="http", retrieved_at=result.retrieved_at, http_status=result.status)
    )


def _acquire_nswec_vtr_dop(key: str, cfg: SourceConfig, inspect_only: bool = False) -> Acquired:
    """Fetch the NSWEC SG2301 LA results index and each district's official DoP table."""
    index = fetch(cfg, cfg.url)
    soup = BeautifulSoup(index.content.decode("utf-8", errors="replace"), "html.parser")
    dop_links: list[tuple[str, str]] = []
    seen_urls: set[str] = set()
    for tr in soup.find_all("tr"):
        dop_a = tr.find("a", href=re.compile(r"/dop/dop$", re.I))
        if not dop_a:
            continue
        href = urljoin(index.final_url, dop_a["href"])
        if href in seen_urls:
            continue
        seen_urls.add(href)
        first_cell = tr.find(["td", "th"])
        district = " ".join(first_cell.get_text(" ", strip=True).split()) if first_cell else ""
        district = re.sub(r"\s*\*+$", "", district)
        dop_links.append((district, href))
    if len(dop_links) != TOTAL_SEATS:
        raise PipelineError(f"expected {TOTAL_SEATS} district DoP links on {cfg.url}, found {len(dop_links)}")

    targets = dop_links[:2] if inspect_only else dop_links
    pages: list[dict[str, str]] = []
    for district, url in targets:
        res = fetch(cfg, url)
        pages.append({"district": district, "url": res.final_url, "html": res.content.decode("utf-8", errors="replace")})
    bundle = json.dumps({"index_url": index.final_url, "total_districts": len(dop_links), "pages": pages}).encode("utf-8")
    return Acquired(key, bundle, dict(acquisition="http", retrieved_at=index.retrieved_at, http_status=index.status))


def _parse_nswec_vtr_dop(data: bytes) -> tuple[list[str], list[dict[str, str]]]:
    payload = json.loads(data.decode("utf-8"))
    header = ["District", "Candidate", "Party", "Final Votes"]
    records: list[dict[str, str]] = []
    for page in payload["pages"]:
        district = page["district"]
        soup = BeautifulSoup(page["html"], "html.parser")
        table = soup.find("table")
        if table is None:
            raise PipelineError(f"{district}: no DoP table found at {page['url']}")
        for tr in table.find_all("tr"):
            cells = [" ".join(c.get_text(" ", strip=True).split()) for c in tr.find_all(["th", "td"])]
            if len(cells) < 3:
                continue
            pct_cell = cells[-1]
            if not re.fullmatch(r"\d+(?:\.\d+)?%", pct_cell):
                continue
            cand_raw = cells[0]
            if NON_CANDIDATE_ROW.match(cand_raw):
                continue
            votes_cell = re.sub(r"^ELECTED\s+", "", cells[-2], flags=re.I).strip()
            # NSWEC formats column 0 as "SURNAME Given PARTY_CODE" (or without code for IND)
            parts = cand_raw.rsplit(" ", 1)
            if len(parts) == 2 and re.fullmatch(r"[A-Z]{2,6}", parts[1]):
                cand_name, party_code = parts[0], parts[1]
            else:
                cand_name, party_code = cand_raw, ""
            records.append({
                "District": district,
                "Candidate": cand_name,
                "Party": party_code,
                "Final Votes": votes_cell,
            })
    return header, records


def read_table(data: bytes, cfg: dict[str, Any]) -> tuple[list[str], list[dict[str, str]]]:
    fmt = str(cfg.get("format", "csv")).lower()
    if fmt == "nswec_vtr_dop":
        return _parse_nswec_vtr_dop(data)
    if fmt == "zip":
        member = str(cfg.get("zip_member", "")).strip()
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            if not member:
                raise PipelineError(f"zip_member must be set; archive contains: {zf.namelist()}")
            data = zf.read(member)
        fmt = "xlsx" if member.lower().endswith((".xlsx", ".xlsm")) else "csv"

    if fmt == "csv":
        text = data.decode(str(cfg.get("encoding", "utf-8-sig")))
        rows = [list(r) for r in csv.reader(io.StringIO(text))]
    elif fmt == "xlsx":
        import openpyxl  # imported lazily: only needed for xlsx payloads

        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        sheet = str(cfg.get("sheet", "")).strip()
        ws = wb[sheet] if sheet else wb.active
        rows = [["" if v is None else str(v) for v in r] for r in ws.iter_rows(values_only=True)]
    else:
        raise PipelineError(f"unsupported format '{fmt}'")

    rows = rows[int(cfg.get("skip_rows", 0)):]
    if not rows:
        raise PipelineError("table is empty after skip_rows")
    header = [h.strip() for h in rows[0]]
    records = [
        dict(zip(header, (c.strip() for c in r)))
        for r in rows[1:]
        if any(c.strip() for c in r)
    ]
    return header, records


def parse_int(value: str, context: str) -> int:
    text = value.replace(",", "").strip()
    if re.fullmatch(r"\d+", text):
        return int(text)
    if re.fullmatch(r"\d+\.0+", text):  # integral numbers exported from Excel
        return int(text.split(".")[0])
    raise PipelineError(f"{context}: '{value}' is not a whole vote count")


def map_rows(key: str, header: list[str], records: list[dict[str, str]], cfg: dict[str, Any]) -> list[Row]:
    columns = cfg.get("columns", {})
    missing = [k for k in REQUIRED_COLUMNS if not str(columns.get(k, "")).strip()]
    if missing:
        raise PipelineError(
            f"[baseline.{key}.columns] missing {missing}. Headers in the file: {header}"
        )
    absent = [columns[k] for k in REQUIRED_COLUMNS if columns[k] not in header]
    if absent:
        raise PipelineError(f"{key}: configured columns {absent} not in file headers {header}")

    filter_col = str(cfg.get("filter_column", "")).strip()
    filter_val = str(cfg.get("filter_value", "")).strip()
    if filter_col and filter_col not in header:
        raise PipelineError(f"{key}: filter_column '{filter_col}' not in file headers {header}")
    aggregate = cfg.get("aggregate_by_candidate") is True

    rows: list[Row] = []
    agg_votes: dict[tuple[str, str], int] = defaultdict(int)
    agg_party: dict[tuple[str, str], str] = {}
    skipped = 0
    for i, rec in enumerate(records, start=2):
        if filter_col and rec.get(filter_col, "") != filter_val:
            skipped += 1
            continue
        candidate = rec[columns["candidate"]]
        if not candidate or NON_CANDIDATE_ROW.match(candidate):
            skipped += 1
            continue
        district = rec[columns["district"]]
        if not district:
            raise PipelineError(f"{key} row {i}: blank district")
        cand_clean = " ".join(candidate.split())
        votes = parse_int(rec[columns["votes"]], f"{key} row {i}")
        if aggregate:
            ident = (district, cand_clean)
            agg_votes[ident] += votes
            agg_party.setdefault(ident, rec[columns["party"]])
        else:
            rows.append(Row(district, cand_clean, rec[columns["party"]], votes))
    if aggregate:
        rows = [Row(d, c, agg_party[(d, c)], v) for (d, c), v in sorted(agg_votes.items())]
        print(f"{key}: {len(rows)} aggregated candidate rows from {len(records)} source rows ({skipped} skipped)")
    else:
        print(f"{key}: {len(rows)} candidate rows parsed, {skipped} non-candidate rows skipped")
    return rows


# ---------------------------------------------------------------------------
# Assembly
# ---------------------------------------------------------------------------
def group(rows: list[Row], key: str) -> dict[str, list[Row]]:
    out: dict[str, list[Row]] = defaultdict(list)
    seen: set[tuple[str, str]] = set()
    for r in rows:
        ident = (r.district, r.candidate)
        if ident in seen:
            raise PipelineError(f"{key}: duplicate row for {ident}")
        seen.add(ident)
        out[r.district].append(r)
    return out


def build_seat(district: str, fp: list[Row], tcp: list[Row]) -> SeatBaseline:
    formal = sum(r.votes for r in fp)
    if formal <= 0:
        raise PipelineError(f"{district}: no formal votes")
    primaries = [
        CandidateResult(name=r.candidate, party_raw=r.party_raw, party=candidate_party(r.party_raw),
                        votes=r.votes, pct=round(100 * r.votes / formal, 4))
        for r in sorted(fp, key=lambda r: (-r.votes, r.candidate))
    ]
    if len(tcp) != 2:
        raise PipelineError(f"{district}: expected 2 two-candidate-preferred rows, found {len(tcp)}")
    party_by_name = {c.name: c for c in primaries}
    tcp_total = sum(r.votes for r in tcp)
    tcp_cands = []
    for r in tcp:
        if r.candidate not in party_by_name:
            raise PipelineError(
                f"{district}: 2CP candidate '{r.candidate}' not among primary candidates "
                f"{sorted(party_by_name)} (name formats differ between files?)"
            )
        prim = party_by_name[r.candidate]
        tcp_cands.append(CandidateResult(name=r.candidate, party_raw=prim.party_raw, party=prim.party,
                                         votes=r.votes, pct=round(100 * r.votes / tcp_total, 4)))
    tcp_cands.sort(key=lambda c: (-c.votes, c.name))
    winner = tcp_cands[0]
    parties = {c.party for c in tcp_cands}
    classic = Party.ALP in parties and not (parties - {Party.ALP} - COALITION_MEMBERS) and len(parties) == 2
    alp_pct = next((c.pct for c in tcp_cands if c.party == Party.ALP), None) if classic else None
    return SeatBaseline(
        district=district,
        formal_votes=formal,
        primaries=primaries,
        tcp=tcp_cands,
        tcp_total_votes=tcp_total,
        winner_name=winner.name,
        winner_party=winner.party,
        margin_pct=round(winner.pct - 50, 4),
        contest="ALP_v_COALITION" if classic else "OTHER",
        alp_tcp_pct=alp_pct,
    )


def statewide_tpp(seats: list[SeatBaseline], override: dict[str, Any]) -> StatewideTpp:
    if override.get("enabled") is True:
        if "alp_pct" not in override or not override.get("url") or not override.get("description"):
            raise PipelineError("statewide_tpp_override enabled but alp_pct/url/description missing")
        alp = float(override["alp_pct"])
        return StatewideTpp(alp_pct=alp, coalition_pct=round(100 - alp, 4), method="published_figure",
                            seats_included=TOTAL_SEATS, source_url=override["url"], note=override["description"])
    alp_votes = coal_votes = n = 0
    for s in seats:
        if s.contest != "ALP_v_COALITION":
            continue
        n += 1
        for c in s.tcp:
            if c.party == Party.ALP:
                alp_votes += c.votes
            else:
                coal_votes += c.votes
    if n == 0:
        raise PipelineError("no ALP-v-Coalition seats found; cannot derive a 2PP baseline")
    alp = round(100 * alp_votes / (alp_votes + coal_votes), 4)
    return StatewideTpp(
        alp_pct=alp, coalition_pct=round(100 - alp, 4), method="derived_classic_seats", seats_included=n,
        alp_votes=alp_votes, coalition_votes=coal_votes,
        note=(f"Derived by summing NSWEC final 2CP votes in the {n} districts where the final two were "
              "Labor and a Liberal/National candidate. Seats with other final pairings are excluded, so "
              "this is not an official statewide two-party-preferred figure."),
    )


def build_baseline(acquired: dict[str, Acquired], tables: dict[str, list[Row]], sources: dict[str, Any]) -> Baseline2023:
    fp = group(tables["first_preferences"], "first_preferences")
    tcp = group(tables["two_candidate_preferred"], "two_candidate_preferred")
    if set(fp) != set(tcp):
        raise PipelineError(
            f"district mismatch between files: only-FP={sorted(set(fp) - set(tcp))}, "
            f"only-2CP={sorted(set(tcp) - set(fp))}"
        )
    if len(fp) != TOTAL_SEATS:
        raise PipelineError(f"expected {TOTAL_SEATS} districts, found {len(fp)}")
    seats = [build_seat(d, fp[d], tcp[d]) for d in sorted(fp)]

    totals: dict[Party, int] = defaultdict(int)
    for s in seats:
        for c in s.primaries:
            totals[c.party] += c.votes
    grand = sum(totals.values())
    statewide_primary = {p: PartyTotal(votes=v, pct=round(100 * v / grand, 4)) for p, v in sorted(totals.items())}

    records = []
    for key in DATASETS:
        acq = acquired[key]
        cfg = get_source(f"baseline.{key}", sources)
        path, digest = raw_target(acq.data, f"nswec_2023/{key}", acq.record_kwargs["retrieved_at"], _ext(cfg))
        records.append(SourceRecord(
            source_id=f"nswec.sg2301.{key}.{digest[:12]}",
            description=cfg.raw["description"],
            publisher=cfg.raw["publisher"],
            url=cfg.url,
            sha256=digest,
            raw_path=repo_relative_path(path),
            **acq.record_kwargs,
        ))

    return Baseline2023(
        schema_version=SCHEMA_VERSION,
        election="2023 New South Wales state election",
        election_date=BASELINE_ELECTION_DATE,
        chamber="Legislative Assembly",
        total_seats=TOTAL_SEATS,
        seats=seats,
        statewide_primary=statewide_primary,
        statewide_tpp=statewide_tpp(seats, sources["baseline"].get("statewide_tpp_override", {})),
        provenance=Provenance(
            generated_at=utc_now(), generator="pipeline.fetch_baseline", pipeline_version=pipeline_version(),
            git_commit=git_commit(), sources=records,
        ),
    )


def _ext(cfg: SourceConfig) -> str:
    fmt = str(cfg.raw.get("format", "csv")).lower()
    return "json" if fmt == "nswec_vtr_dop" else fmt


def repo_relative_path(path: Path) -> str:
    return repo_relative(path)


def _comparable(model: Baseline2023) -> dict[str, Any]:
    data = model.model_dump(mode="json")
    data.pop("provenance")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--inspect", action="store_true", help="print headers and first rows, write nothing")
    parser.add_argument("--from-file", action="append", default=[], metavar="DATASET=PATH",
                        help=f"use a locally downloaded file; DATASET is one of {DATASETS}")
    parser.add_argument("--force", action="store_true", help="replace an existing baseline whose content differs")
    args = parser.parse_args(argv)

    sources = load_sources()
    local: dict[str, Path] = {}
    for item in args.from_file:
        key, _, path = item.partition("=")
        if key not in DATASETS or not path:
            parser.error(f"--from-file expects DATASET=PATH with DATASET in {DATASETS}")
        local[key] = Path(path)

    acquired: dict[str, Acquired] = {}
    tables: dict[str, list[Row]] = {}
    for key in DATASETS:
        cfg = get_source(f"baseline.{key}", sources)
        acq = acquire(key, cfg, local.get(key), inspect_only=args.inspect)
        header, records = read_table(acq.data, cfg.raw)
        if args.inspect:
            print(f"\n== {key} ({len(records)} data rows) ==\nheaders: {header}")
            for rec in records[:5]:
                print(rec)
            continue
        acquired[key] = acq
        tables[key] = map_rows(key, header, records, cfg.raw)
    if args.inspect:
        return EXIT_NO_CHANGE

    baseline = build_baseline(acquired, tables, sources)
    if BASELINE_FILE.exists():
        existing = Baseline2023.model_validate_json(BASELINE_FILE.read_text(encoding="utf-8"))
        if _comparable(existing) == _comparable(baseline):
            print("baseline unchanged; existing verified file kept")
            return EXIT_NO_CHANGE
        if not args.force:
            raise PipelineError("parsed baseline differs from the existing verified file; re-run with --force after review")
    # Persist raw evidence first, then the verified file that references it.
    for key in DATASETS:
        acq = acquired[key]
        save_raw(acq.data, f"nswec_2023/{key}", acq.record_kwargs["retrieved_at"], _ext(get_source(f"baseline.{key}", sources)))
    write_json_atomic(BASELINE_FILE, baseline)
    print(f"wrote {BASELINE_FILE} ({len(baseline.seats)} seats)")
    return EXIT_UPDATED


if __name__ == "__main__":
    try:
        sys.exit(main())
    except PipelineError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(EXIT_ERROR)
