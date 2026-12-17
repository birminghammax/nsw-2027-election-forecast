"""Deterministic multi-party seat-projection engine for the 2027 NSW election.

Inputs (all must already be verified):
  data/verified/baseline_2023.json   NSWEC 2023 results (required)
  data/verified/polls.json           verified polls (required)
  data/verified/regions.json         district -> region map (optional)
  data/verified/seat_changes.json    sourced by-elections / party changes (optional)

Method
  1. Weighted 2PP and 5-party primary vote aggregates (ALP, Coalition, GRN, ONP,
     OTH) using recency (45-day half-life, 180-day window), sample-size, and
     house-repeat weights. The aggregate is "as of" the latest fieldwork end
     date, never the wall clock, so identical inputs always give identical outputs.
  2. Seat-level primary vote projections derived from verified 2023 NSWEC
     district baselines (and verified post-2023 by-election baselines where
     present in seat_changes.json), with One Nation growth concentrated by each
     seat's verified 2023 non-metro / minor-right baseline affinity (normalized
     to formal-vote-weighted mean 1.0 statewide).
  3. Iterative NSWEC preference-flow simulation down to the final two candidates
     (2CP) in every one of the 93 electorates, unlocking non-classic contests
     (e.g. ALP v ONP, NAT v ONP, LIB v IND, GRN v ALP).
  4. A range is produced by re-projecting at aggregate +/- one standard error.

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
    PrimaryAggregate,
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

# Historical NSWEC preference-flow weights between parties (relative weights
# normalized across whichever recipient parties remain active in the count).
PREFERENCE_FLOWS: dict[str, dict[str, float]] = {
    "GRN": {"ALP": 0.82, "IND": 0.65, "LIB": 0.18, "NAT": 0.18, "ONP": 0.08, "SFF": 0.12, "OTH": 0.35},
    "ONP": {"LIB": 0.62, "NAT": 0.64, "SFF": 0.65, "IND": 0.45, "ALP": 0.38, "OTH": 0.45, "GRN": 0.12},
    "SFF": {"ONP": 0.65, "NAT": 0.60, "LIB": 0.56, "IND": 0.50, "ALP": 0.42, "OTH": 0.45, "GRN": 0.15},
    "LIB": {"NAT": 0.85, "ONP": 0.62, "IND": 0.55, "SFF": 0.58, "ALP": 0.35, "OTH": 0.45, "GRN": 0.15},
    "NAT": {"LIB": 0.85, "ONP": 0.64, "SFF": 0.60, "IND": 0.50, "ALP": 0.34, "OTH": 0.45, "GRN": 0.15},
    "IND": {"ALP": 0.55, "GRN": 0.55, "LIB": 0.45, "NAT": 0.45, "ONP": 0.35, "SFF": 0.40, "OTH": 0.50},
    "OTH": {"ALP": 0.50, "LIB": 0.50, "NAT": 0.50, "IND": 0.50, "ONP": 0.45, "GRN": 0.45, "SFF": 0.45},
    "ALP": {"GRN": 0.78, "IND": 0.72, "LIB": 0.68, "NAT": 0.66, "OTH": 0.55, "SFF": 0.45, "ONP": 0.30},
}

# Verified parliamentary leadership metadata as of December 2026.
HOLDER_ROLES: dict[str, str] = {
    "Kogarah": "Premier",
    "Vaucluse": "Opposition Leader",
}

# Methodological parameters (not data). Changing them changes the output and is
# recorded in predictions.json.
DEFAULT_PARAMETERS = dict(
    half_life_days=45.0,
    lookback_days=180,
    sample_size_reference=1000,
    sample_size_cap=5000,
    pollster_repeat_weighting="inverse_sqrt_count",
    swing_method="primary_preference_flow",
    tie_rule="retain_current_holder",
    preference_flows=PREFERENCE_FLOWS,
)

LIMITATIONS = [
    "Pollster house effects are not estimated; the house weight only limits any single pollster's influence.",
    "Seat-level primary swings derive One Nation demographic concentration from verified 2023 NSWEC baseline party shares (normalized to mean 1.0 statewide) rather than seat-level polling.",
    "Preference distributions use uniform NSWEC historical preference-flow weights across all 93 seats; local how-to-vote cards and exhaustion rates vary by electorate.",
    "Candidate retirements, personal-vote sophomore surges, and local campaigns are not modelled beyond verified by-election baselines.",
    "The seat range re-projects at the aggregate +/- one standard error; it is not a probabilistic forecast interval.",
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
# Polling aggregates (2PP + 5-party primary)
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


def aggregate_primary(polls: list[Poll], as_of: date, p: ModelParameters) -> PrimaryAggregate:
    """Compute exponentially weighted 5-party primary vote shares summing to 100.0%."""
    weighted = _weights(polls, as_of, p)
    total_w = sum(w for _, w in weighted)
    if not weighted or total_w <= 0:
        raise PipelineError("no polls inside lookback window for primary aggregate")

    acc = {"ALP": 0.0, "COALITION": 0.0, "GRN": 0.0, "ONP": 0.0, "OTH": 0.0}
    for poll, w in weighted:
        alp = poll.primary.get(Party.ALP, 0.0)
        coal = poll.primary.get(Party.COALITION, 0.0)
        grn = poll.primary.get(Party.GRN, 0.0)
        onp = poll.primary.get(Party.ONP, 0.0)
        oth = (
            poll.primary.get(Party.IND, 0.0)
            + poll.primary.get(Party.OTH, 0.0)
            + poll.primary.get(Party.SFF, 0.0)
        )
        s = alp + coal + grn + onp + oth
        if s <= 0:
            continue
        scale = 100.0 / s
        acc["ALP"] += w * alp * scale
        acc["COALITION"] += w * coal * scale
        acc["GRN"] += w * grn * scale
        acc["ONP"] += w * onp * scale
        acc["OTH"] += w * oth * scale

    alp_pct = round(acc["ALP"] / total_w, 2)
    coal_pct = round(acc["COALITION"] / total_w, 2)
    grn_pct = round(acc["GRN"] / total_w, 2)
    onp_pct = round(acc["ONP"] / total_w, 2)
    oth_pct = round(100.0 - (alp_pct + coal_pct + grn_pct + onp_pct), 2)
    if oth_pct < 0:
        oth_pct = 0.0
    return PrimaryAggregate(
        as_of=as_of,
        alp_pct=alp_pct,
        coalition_pct=coal_pct,
        grn_pct=grn_pct,
        onp_pct=onp_pct,
        oth_pct=oth_pct,
        n_polls=len(weighted),
    )


def regional_aggregate(polls: list[Poll], as_of: date, p: ModelParameters) -> dict[str, float]:
    sums: dict[str, list[float]] = {}
    for x, w in _weights(polls, as_of, p):
        for r in x.regional_tpp:
            acc = sums.setdefault(r.region, [0.0, 0.0])
            acc[0] += w * alp_share(r.alp_pct, r.coalition_pct)
            acc[1] += w
    return {region: s / tw for region, (s, tw) in sums.items() if tw > 0}


# =============================================================================
# Primary-vote + NSWEC preference-flow 2CP seat projection
# =============================================================================
def _seat_base_primaries(seat: SeatBaseline, change: SeatChange | None) -> dict[Party, float]:
    if change and change.by_election_primary:
        return dict(change.by_election_primary)
    totals: dict[Party, float] = {}
    for c in seat.primaries:
        totals[c.party] = totals.get(c.party, 0.0) + c.pct
    return totals


def _onp_affinity_weights(seats: list[SeatBaseline]) -> dict[str, float]:
    """Compute formal-vote-weighted normalized One Nation affinity per seat from 2023 NSWEC baselines."""
    raw: dict[str, float] = {}
    total_votes = 0
    weighted_sum = 0.0
    for s in seats:
        by_party: dict[Party, float] = {}
        for c in s.primaries:
            by_party[c.party] = by_party.get(c.party, 0.0) + c.pct
        nat = by_party.get(Party.NAT, 0.0)
        onp = by_party.get(Party.ONP, 0.0)
        sff = by_party.get(Party.SFF, 0.0)
        grn = by_party.get(Party.GRN, 0.0)
        signal = 0.65 + 0.008 * nat + 0.025 * onp + 0.015 * sff
        dampener = max(0.45, 1.0 - 0.015 * grn)
        score = signal * dampener
        raw[s.district] = score
        total_votes += s.formal_votes
        weighted_sum += s.formal_votes * score
    mean_score = weighted_sum / total_votes if total_votes else 1.0
    return {d: v / mean_score for d, v in raw.items()}


def _grn_affinity_weights(seats: list[SeatBaseline]) -> dict[str, float]:
    """Proportional Greens swing elasticity from 2023 NSWEC Greens baseline (mean 1.0 statewide)."""
    raw: dict[str, float] = {}
    total_votes = 0
    weighted_sum = 0.0
    for s in seats:
        grn = sum(c.pct for c in s.primaries if c.party == Party.GRN)
        score = max(0.35, grn)
        raw[s.district] = score
        total_votes += s.formal_votes
        weighted_sum += s.formal_votes * score
    mean_score = weighted_sum / total_votes if total_votes else 1.0
    return {d: v / mean_score for d, v in raw.items()}


def simulate_2cp(
    primaries: dict[Party, float],
    holder_party: Party,
    flows: dict[str, dict[str, float]] = PREFERENCE_FLOWS,
) -> tuple[Party, Party, float, float | None]:
    """Iteratively eliminate the lowest party using NSWEC preference-flow weights until 2 remain.

    Returns ``(winner, runner_up, winner_tcp_pct, alp_tcp_pct_or_None)``.
    """
    active = {p: float(v) for p, v in primaries.items() if v > 0.0}
    if len(active) < 2:
        raise PipelineError("fewer than 2 active parties in seat primary projection")

    while len(active) > 2:
        elim = min(active, key=lambda p: (active[p], p.value))
        votes = active.pop(elim)
        row = flows.get(elim.value, flows["OTH"])
        weights = {p: row.get(p.value, 0.5) for p in active}
        w_sum = sum(weights.values())
        if w_sum <= 0:
            share = votes / len(active)
            for p in active:
                active[p] += share
        else:
            for p, w in weights.items():
                active[p] += votes * (w / w_sum)

    total = sum(active.values())
    norm = {p: 100.0 * v / total for p, v in active.items()}
    pair = sorted(norm.items(), key=lambda kv: (-kv[1], kv[0].value))
    (p1, v1), (p2, v2) = pair[0], pair[1]
    if abs(v1 - v2) < 1e-6 and holder_party in (p1, p2):
        winner = holder_party
        runner_up = p2 if winner == p1 else p1
        winner_pct = norm[winner]
    else:
        winner, runner_up, winner_pct = p1, p2, v1
    alp_tcp = norm.get(Party.ALP)
    return winner, runner_up, winner_pct, alp_tcp


def project_seat(
    seat: SeatBaseline,
    primary_swing: dict[Party, float],
    onp_affinity: float,
    grn_affinity: float,
    region: str | None,
    change: SeatChange | None,
) -> SeatProjection:
    holder_party = change.new_holder_party if change else seat.winner_party
    holder_name = change.new_holder_name if change else seat.winner_name
    base = _seat_base_primaries(seat, change)

    delta_alp = primary_swing[Party.ALP]
    delta_coal = primary_swing[Party.COALITION]
    delta_grn = primary_swing[Party.GRN]
    delta_onp = primary_swing[Party.ONP]
    delta_oth = primary_swing[Party.OTH]

    onp_swing_s = delta_onp * onp_affinity
    extra_onp = onp_swing_s - delta_onp

    # Project each party's primary vote in this seat.
    proj: dict[Party, float] = {}
    proj[Party.ONP] = max(0.0, base.get(Party.ONP, 0.0) + onp_swing_s)
    proj[Party.ALP] = max(0.0, base.get(Party.ALP, 0.0) + delta_alp - 0.35 * extra_onp)
    proj[Party.GRN] = max(0.0, base.get(Party.GRN, 0.0) + delta_grn * grn_affinity)

    # Split Coalition swing across LIB / NAT according to the seat's 2023 Coalition representation.
    base_lib = base.get(Party.LIB, 0.0)
    base_nat = base.get(Party.NAT, 0.0)
    base_coal = base_lib + base_nat
    coal_swing_s = delta_coal - 0.65 * extra_onp
    if base_coal > 0:
        if base_lib > 0:
            proj[Party.LIB] = max(0.0, base_lib + coal_swing_s * (base_lib / base_coal))
        if base_nat > 0:
            proj[Party.NAT] = max(0.0, base_nat + coal_swing_s * (base_nat / base_coal))
    else:
        proj[Party.LIB] = max(0.0, coal_swing_s)

    # Distribute OTH swing across IND / SFF / OTH proportionally to preserve local IND strength.
    oth_parties = [Party.IND, Party.SFF, Party.OTH]
    base_oth_total = sum(base.get(p, 0.0) for p in oth_parties)
    if base_oth_total > 0:
        for p in oth_parties:
            if base.get(p, 0.0) > 0:
                proj[p] = max(0.0, base[p] + delta_oth * (base[p] / base_oth_total))
    elif delta_oth > 0:
        proj[Party.OTH] = delta_oth

    # Normalize projected seat primaries to 100.0%.
    total_prim = sum(proj.values())
    if total_prim <= 0:
        raise PipelineError(f"{seat.district}: projected primaries summed to 0")
    proj_norm = {p: round(100.0 * v / total_prim, 2) for p, v in proj.items() if v > 0}

    winner, runner_up, winner_pct, alp_tcp = simulate_2cp(proj_norm, holder_party)
    applied_swing = round(alp_tcp - seat.alp_tcp_pct, 4) if (alp_tcp is not None and seat.alp_tcp_pct is not None) else None

    return SeatProjection(
        district=seat.district,
        region=region,
        contest_2023=seat.contest,
        winner_2023_party=seat.winner_party,
        winner_2023_name=seat.winner_name,
        margin_2023_pct=change.by_election_margin_pct if (change and change.by_election_margin_pct is not None) else seat.margin_pct,
        current_holder_party=holder_party,
        current_holder_name=holder_name,
        holder_role=HOLDER_ROLES.get(seat.district),
        holder_change_source=change.source_url if change else None,
        alp_tcp_2023=seat.alp_tcp_pct,
        swing_basis="primary_2cp",
        applied_swing_to_alp=applied_swing,
        alp_tcp_projected=round(alp_tcp, 4) if alp_tcp is not None else None,
        projected_tcp_pair=f"{winner.value} v {runner_up.value}",
        projected_runner_up=runner_up,
        projected_winner=winner,
        projected_winner_tcp_pct=round(winner_pct, 4),
        projected_margin_pct=round(abs(winner_pct - 50.0), 4),
        projected_primaries=proj_norm,
        method="primary_preference_flow",
        projected_change=winner != holder_party,
    )


def project_all(inputs: Inputs, primary_swing: dict[Party, float]) -> list[SeatProjection]:
    changes: dict[str, SeatChange] = {}
    if inputs.changes:
        for c in sorted(inputs.changes.changes, key=lambda c: c.effective_date):
            changes[c.district] = c  # latest change wins
    onp_aff = _onp_affinity_weights(inputs.baseline.seats)
    grn_aff = _grn_affinity_weights(inputs.baseline.seats)
    out = []
    for seat in inputs.baseline.seats:
        region = inputs.regions.districts[seat.district] if inputs.regions else None
        out.append(project_seat(seat, primary_swing, onp_aff[seat.district], grn_aff[seat.district], region, changes.get(seat.district)))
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
def _compute_primary_swing(baseline: Baseline2023, prim: PrimaryAggregate) -> dict[Party, float]:
    sp = baseline.statewide_primary
    base_alp = sp[Party.ALP].pct
    base_coal = sp[Party.LIB].pct + sp[Party.NAT].pct
    base_grn = sp[Party.GRN].pct
    base_onp = sp[Party.ONP].pct
    base_oth = sp[Party.IND].pct + sp[Party.SFF].pct + sp[Party.OTH].pct
    return {
        Party.ALP: round(prim.alp_pct - base_alp, 4),
        Party.COALITION: round(prim.coalition_pct - base_coal, 4),
        Party.GRN: round(prim.grn_pct - base_grn, 4),
        Party.ONP: round(prim.onp_pct - base_onp, 4),
        Party.OTH: round(prim.oth_pct - base_oth, 4),
    }


def build_predictions(inputs: Inputs, params: ModelParameters) -> Predictions:
    polls = list(inputs.polls.polls)
    as_of = max(p.fieldwork_end for p in polls)
    result = aggregate(polls, as_of, params)
    if result is None:
        raise PipelineError("no polls inside the lookback window; refusing to project")
    agg, weighted = result
    prim_agg = aggregate_primary(polls, as_of, params)

    baseline_tpp = inputs.baseline.statewide_tpp
    statewide_swing = agg.alp_pct - baseline_tpp.alp_pct
    primary_swing = _compute_primary_swing(inputs.baseline, prim_agg)

    seats = project_all(inputs, primary_swing)
    blocs = bloc_totals(seats)
    ranges: dict[str, list[int]] = {b: [n] for b, n in blocs.items()}
    for delta in (-agg.standard_error, agg.standard_error):
        shifted = dict(primary_swing)
        shifted[Party.ALP] = primary_swing[Party.ALP] + delta
        shifted[Party.COALITION] = primary_swing[Party.COALITION] - delta * 0.5
        shifted[Party.ONP] = primary_swing[Party.ONP] - delta * 0.5
        alt = bloc_totals(project_all(inputs, shifted))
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
        primary_aggregate=prim_agg,
        swing=SwingSummary(
            baseline_alp_tpp=baseline_tpp.alp_pct,
            baseline_method=baseline_tpp.method,
            statewide_swing_to_alp=round(statewide_swing, 4),
            regional_swing_to_alp={},
            primary_swing=primary_swing,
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
    params = ModelParameters(**DEFAULT_PARAMETERS)
    predictions = build_predictions(inputs, params)

    p_agg = predictions.primary_aggregate
    print(
        f"aggregate ALP 2PP {predictions.aggregate.alp_pct:.2f} (as of {predictions.aggregate.as_of}); "
        f"primaries ALP {p_agg.alp_pct:.1f}% / L/NP {p_agg.coalition_pct:.1f}% / ONP {p_agg.onp_pct:.1f}% / "
        f"GRN {p_agg.grn_pct:.1f}% / OTH {p_agg.oth_pct:.1f}%; "
        f"seats {predictions.seat_totals}; {predictions.majority.outcome}"
    )
    if PREDICTIONS_FILE.exists():
        try:
            existing = Predictions.model_validate_json(PREDICTIONS_FILE.read_text(encoding="utf-8"))
            if _comparable(existing) == _comparable(predictions):
                print("predictions unchanged")
                return EXIT_NO_CHANGE
        except Exception:
            pass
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
