"""Deterministic seat-projection engine for the 2027 NSW election.

Inputs (all must already be verified):
  data/verified/baseline_2023.json   NSWEC 2023 results (required)
  data/verified/polls.json           verified polls (required)
  data/verified/regions.json         district -> region map (optional)
  data/verified/seat_changes.json    sourced by-elections / party changes (optional)

Method
  1. Weighted 2PP aggregate. Each poll's ALP 2PP is normalised to an ALP share of
     the two-party total, then weighted by
        recency  0.5 ** (age_days / half_life_days)
        size     sqrt(min(n, cap) / reference)
        house    1 / sqrt(polls by that pollster inside the lookback window)
     The aggregate is "as of" the latest fieldwork end date, never the wall
     clock, so identical inputs always give identical outputs.
  2. Swing = aggregate ALP 2PP - 2023 baseline ALP 2PP (statewide), or per
     region when a region map and regional poll breakdowns both exist.
  3. Seats whose 2023 final count was Labor v Liberal/National and whose current
     holder is Labor/Liberal/National get the swing applied to the 2023 ALP 2CP.
     All other seats are retained by the current holder and flagged.
  4. A range is produced by re-projecting at aggregate ± one standard error.

Exit codes: 0 written, 10 unchanged (content identical), 1 error.
"""

from __future__ import annotations

import argparse
import math
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from .config import (
    BASELINE_FILE,
    EXIT_ERROR,
    EXIT_NO_CHANGE,
    EXIT_UPDATED,
    MAJORITY_THRESHOLD,
    POLLS_FILE,
    PREDICTIONS_FILE,
    REGIONS_FILE,
    SEAT_CHANGES_FILE,
    TARGET_ELECTION_DATE,
    TOTAL_SEATS,
    repo_relative,
)
from .provenance import PipelineError, git_commit, pipeline_version, sha256_file, utc_now, write_json_atomic
from .schemas import (
    MAJOR_PARTIES,
    SCHEMA_VERSION,
    Baseline2023,
    BlocRange,
    InputFile,
    MajorityStatus,
    ModelParameters,
    Party,
    Poll,
    PollsFile,
    PollWeight,
    Predictions,
    Provenance,
    RegionMap,
    SeatBaseline,
    SeatChange,
    SeatChangesFile,
    SeatProjection,
    SwingSummary,
    TppAggregate,
    TrendPoint,
    bloc_of,
    pollster_key,
)

# Methodological parameters (not data). Changing them changes the output and is
# recorded in predictions.json.
DEFAULT_PARAMETERS = dict(
    half_life_days=45.0,
    lookback_days=180,
    sample_size_reference=1000,
    sample_size_cap=5000,
    pollster_repeat_weighting="inverse_sqrt_count",
    tie_rule="retain_current_holder",
)

LIMITATIONS = [
    "Pollster house effects are not estimated; the house weight only limits any single pollster's influence.",
    "Seats whose 2023 final count was not Labor v Liberal/National, or whose current holder is not Labor/Liberal/National, are retained by the current holder without modelling.",
    "Candidate effects, retirements, sophomore surges and local campaigns are not modelled.",
    "The seat range re-projects at the aggregate ± one standard error; it is not a probabilistic forecast interval.",
]


@dataclass(frozen=True)
class Inputs:
    baseline: Baseline2023
    polls: PollsFile
    regions: RegionMap | None
    changes: SeatChangesFile | None
    files: list[Path]


def _load(path: Path, model: type, required: bool) -> Any:
    if not path.exists():
        if required:
            raise PipelineError(f"required input {repo_relative(path)} is missing; run the fetch/scrape step first")
        return None
    return model.model_validate_json(path.read_text(encoding="utf-8"))


def load_inputs() -> Inputs:
    baseline = _load(BASELINE_FILE, Baseline2023, True)
    polls = _load(POLLS_FILE, PollsFile, True)
    regions = _load(REGIONS_FILE, RegionMap, False)
    changes = _load(SEAT_CHANGES_FILE, SeatChangesFile, False)
    districts = {s.district for s in baseline.seats}
    if regions and set(regions.districts) != districts:
        raise PipelineError("regions.json districts do not match the 2023 baseline")
    if changes:
        unknown = {c.district for c in changes.changes} - districts
        if unknown:
            raise PipelineError(f"seat_changes.json references unknown districts {sorted(unknown)}")
    files = [p for p in (BASELINE_FILE, POLLS_FILE, REGIONS_FILE, SEAT_CHANGES_FILE) if p.exists()]
    return Inputs(baseline, polls, regions, changes, files)


# =============================================================================
# Polling aggregate
# =============================================================================
def alp_share(alp: float, coalition: float) -> float:
    return 100.0 * alp / (alp + coalition)


def _weights(polls: list[Poll], as_of: date, p: ModelParameters) -> list[tuple[Poll, float]]:
    window = [x for x in polls if x.fieldwork_end <= as_of and (as_of - x.fieldwork_end).days <= p.lookback_days]
    counts = Counter(pollster_key(x.pollster) for x in window)
    out = []
    for x in window:
        recency = 0.5 ** ((as_of - x.fieldwork_end).days / p.half_life_days)
        size = math.sqrt(min(x.sample_size, p.sample_size_cap) / p.sample_size_reference)
        house = 1.0 / math.sqrt(counts[pollster_key(x.pollster)])
        out.append((x, recency * size * house))
    return out


def aggregate(polls: list[Poll], as_of: date, p: ModelParameters) -> tuple[TppAggregate, list[tuple[Poll, float]]] | None:
    weighted = _weights(polls, as_of, p)
    total = sum(w for _, w in weighted)
    if not weighted or total <= 0:
        return None
    shares = [(alp_share(x.tpp_alp, x.tpp_coalition), w, x.sample_size) for x, w in weighted]
    mean = sum(s * w for s, w, _ in shares) / total
    n_eff = total ** 2 / sum(w ** 2 / n for _, w, n in shares)
    sampling_var = (mean / 100) * (1 - mean / 100) / n_eff * 1e4
    between_var = sum(w * (s - mean) ** 2 for s, w, _ in shares) / total
    agg = TppAggregate(
        as_of=as_of,
        alp_pct=round(mean, 4),
        coalition_pct=round(100 - mean, 4),
        standard_error=round(math.sqrt(sampling_var + between_var), 4),
        n_polls=len(weighted),
        effective_sample_size=round(n_eff, 1),
    )
    return agg, weighted


def regional_aggregate(polls: list[Poll], as_of: date, p: ModelParameters) -> dict[str, float]:
    sums: dict[str, list[float]] = {}
    for x, w in _weights(polls, as_of, p):
        for r in x.regional_tpp:
            acc = sums.setdefault(r.region, [0.0, 0.0])
            acc[0] += w * alp_share(r.alp_pct, r.coalition_pct)
            acc[1] += w
    return {region: s / tw for region, (s, tw) in sums.items() if tw > 0}


# =============================================================================
# Seat projection
# =============================================================================
def regional_baselines(seats: list[SeatBaseline], regions: RegionMap) -> dict[str, float]:
    sums: dict[str, list[int]] = {}
    for s in seats:
        if s.contest != "ALP_v_COALITION":
            continue
        acc = sums.setdefault(regions.districts[s.district], [0, 0])
        for c in s.tcp:
            acc[0 if c.party == Party.ALP else 1] += c.votes
    return {r: 100 * a / (a + b) for r, (a, b) in sums.items() if a + b}


def project_seat(seat: SeatBaseline, swing: float, basis: str, region: str | None,
                 change: SeatChange | None) -> SeatProjection:
    holder_party = change.new_holder_party if change else seat.winner_party
    holder_name = change.new_holder_name if change else seat.winner_name
    common = dict(
        district=seat.district, region=region, contest_2023=seat.contest,
        winner_2023_party=seat.winner_party, winner_2023_name=seat.winner_name,
        margin_2023_pct=seat.margin_pct, current_holder_party=holder_party, current_holder_name=holder_name,
        holder_change_source=change.source_url if change else None, alp_tcp_2023=seat.alp_tcp_pct,
    )
    if seat.contest == "ALP_v_COALITION" and holder_party in MAJOR_PARTIES and seat.alp_tcp_pct is not None:
        projected = min(100.0, max(0.0, seat.alp_tcp_pct + swing))
        coalition_party = next(c.party for c in seat.tcp if c.party != Party.ALP)
        if projected > 50:
            winner = Party.ALP
        elif projected < 50:
            winner = coalition_party
        else:
            winner = holder_party  # tie rule: retain current holder
        return SeatProjection(
            **common, swing_basis=basis, applied_swing_to_alp=round(swing, 4),
            alp_tcp_projected=round(projected, 4), projected_winner=winner,
            projected_margin_pct=round(abs(projected - 50), 4), method="swing_applied",
            projected_change=winner != holder_party,
        )
    return SeatProjection(
        **common, swing_basis="none", applied_swing_to_alp=None, alp_tcp_projected=None,
        projected_winner=holder_party, projected_margin_pct=None, method="retained_non_classic",
        projected_change=False,
    )


def project_all(inputs: Inputs, statewide_swing: float, regional_swing: dict[str, float]) -> list[SeatProjection]:
    changes: dict[str, SeatChange] = {}
    if inputs.changes:
        for c in sorted(inputs.changes.changes, key=lambda c: c.effective_date):
            changes[c.district] = c  # latest change wins
    out = []
    for seat in inputs.baseline.seats:
        region = inputs.regions.districts[seat.district] if inputs.regions else None
        if region is not None and region in regional_swing:
            swing, basis = regional_swing[region], "regional"
        else:
            swing, basis = statewide_swing, "statewide"
        out.append(project_seat(seat, swing, basis, region, changes.get(seat.district)))
    return out


def bloc_totals(seats: list[SeatProjection]) -> dict[str, int]:
    totals = {"ALP": 0, "COALITION": 0, "OTHERS": 0}
    for s in seats:
        totals[bloc_of(s.projected_winner)] += 1
    return totals


def majority(blocs: dict[str, int]) -> MajorityStatus:
    largest = max(blocs, key=lambda b: (blocs[b], b == "ALP", b == "COALITION"))
    if blocs["ALP"] >= MAJORITY_THRESHOLD:
        outcome = "ALP majority"
    elif blocs["COALITION"] >= MAJORITY_THRESHOLD:
        outcome = "Coalition majority"
    else:
        outcome = "Hung parliament"
    return MajorityStatus(threshold=MAJORITY_THRESHOLD, outcome=outcome, largest_bloc=largest,
                          largest_bloc_seats=blocs[largest])


# =============================================================================
# Orchestration
# =============================================================================
def build_predictions(inputs: Inputs, params: ModelParameters) -> Predictions:
    polls = list(inputs.polls.polls)
    as_of = max(p.fieldwork_end for p in polls)
    result = aggregate(polls, as_of, params)
    if result is None:
        raise PipelineError("no polls inside the lookback window; refusing to project")
    agg, weighted = result

    baseline_tpp = inputs.baseline.statewide_tpp
    statewide_swing = agg.alp_pct - baseline_tpp.alp_pct
    regional_swing: dict[str, float] = {}
    if params.swing_method == "regional":
        assert inputs.regions is not None
        base = regional_baselines(inputs.baseline.seats, inputs.regions)
        current = regional_aggregate(polls, as_of, params)
        regional_swing = {r: current[r] - base[r] for r in sorted(current) if r in base}

    seats = project_all(inputs, statewide_swing, regional_swing)
    blocs = bloc_totals(seats)
    ranges: dict[str, list[int]] = {b: [n] for b, n in blocs.items()}
    for delta in (-agg.standard_error, agg.standard_error):
        alt = bloc_totals(project_all(
            inputs, statewide_swing + delta, {r: s + delta for r, s in regional_swing.items()}))
        for b, n in alt.items():
            ranges[b].append(n)

    seat_totals = Counter(s.projected_winner for s in seats)
    total_w = sum(w for _, w in weighted)
    trend = []
    for d in sorted({p.fieldwork_end for p in polls}):
        point = aggregate(polls, d, params)
        if point:
            trend.append(TrendPoint(date=d, alp_pct=point[0].alp_pct, coalition_pct=point[0].coalition_pct,
                                    n_polls=point[0].n_polls))

    sources = {s.source_id: s for s in [*inputs.baseline.provenance.sources, *inputs.polls.provenance.sources]}
    return Predictions(
        schema_version=SCHEMA_VERSION,
        election_date=TARGET_ELECTION_DATE,
        total_seats=TOTAL_SEATS,
        majority_threshold=MAJORITY_THRESHOLD,
        aggregate=agg,
        swing=SwingSummary(
            baseline_alp_tpp=baseline_tpp.alp_pct, baseline_method=baseline_tpp.method,
            statewide_swing_to_alp=round(statewide_swing, 4),
            regional_swing_to_alp={r: round(s, 4) for r, s in regional_swing.items()},
        ),
        seat_totals={p: n for p, n in sorted(seat_totals.items())},
        bloc_totals=blocs,
        bloc_ranges={b: BlocRange(low=min(v), central=v[0], high=max(v)) for b, v in ranges.items()},
        majority=majority(blocs),
        seats=seats,
        trend=trend,
        poll_weights=sorted(
            (PollWeight(poll_id=x.poll_id, pollster=x.pollster, fieldwork_end=x.fieldwork_end,
                        weight=round(w / total_w, 6), source_url=x.source_url) for x, w in weighted),
            key=lambda pw: (-pw.weight, pw.poll_id),
        ),
        parameters=params,
        limitations=LIMITATIONS + ([
            f"Statewide 2023 baseline 2PP is {baseline_tpp.method.replace('_', ' ')}: {baseline_tpp.note}"
        ]),
        provenance=Provenance(
            generated_at=utc_now(), generator="pipeline.model", pipeline_version=pipeline_version(),
            git_commit=git_commit(), sources=list(sources.values()),
            inputs=[InputFile(path=repo_relative(f), sha256=sha256_file(f)) for f in inputs.files],
        ),
    )


def _comparable(p: Predictions) -> dict[str, Any]:
    data = p.model_dump(mode="json")
    data["provenance"].pop("generated_at")
    data["provenance"].pop("git_commit")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    inputs = load_inputs()
    has_regional = inputs.regions is not None and any(p.regional_tpp for p in inputs.polls.polls)
    params = ModelParameters(**DEFAULT_PARAMETERS, swing_method="regional" if has_regional else "uniform")
    predictions = build_predictions(inputs, params)

    print(f"aggregate ALP 2PP {predictions.aggregate.alp_pct:.2f} (as of {predictions.aggregate.as_of}); "
          f"seats {predictions.bloc_totals}; {predictions.majority.outcome}")
    if PREDICTIONS_FILE.exists():
        existing = Predictions.model_validate_json(PREDICTIONS_FILE.read_text(encoding="utf-8"))
        if _comparable(existing) == _comparable(predictions):
            print("predictions unchanged")
            return EXIT_NO_CHANGE
    if args.dry_run:
        return EXIT_UPDATED
    write_json_atomic(PREDICTIONS_FILE, predictions)
    print(f"wrote {PREDICTIONS_FILE}")
    return EXIT_UPDATED


if __name__ == "__main__":
    try:
        sys.exit(main())
    except PipelineError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(EXIT_ERROR)
