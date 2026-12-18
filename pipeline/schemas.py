"""Pydantic schemas for every file in ``data/verified/``.

These models are the only gate between downloaded material and the verified
dataset. Anything that fails validation is rejected; nothing is "repaired" with
guessed or default values.

Export JSON Schema for the frontend / external auditors with::

    python -m pipeline.schemas --export data/schemas
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, datetime, timezone
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlparse

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    field_validator,
    model_validator,
)

from .config import BASELINE_ELECTION_DATE, MAJORITY_THRESHOLD, TARGET_ELECTION_DATE, TOTAL_SEATS

SCHEMA_VERSION = "1.0.0"
PCT_TOLERANCE = 0.001  # stored percentages are rounded to 4 d.p.

Pct = Annotated[float, Field(ge=0.0, le=100.0, allow_inf_nan=False)]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
RepoPath = Annotated[str, Field(pattern=r"^data/[A-Za-z0-9_./\-]+$")]
SourceId = Annotated[str, Field(min_length=3, pattern=r"^[a-z0-9_.:\-]+$")]


class Party(StrEnum):
    ALP = "ALP"
    LIB = "LIB"
    NAT = "NAT"
    COALITION = "COALITION"  # poll-level combined Liberal + National figure only
    GRN = "GRN"
    ONP = "ONP"
    SFF = "SFF"
    IND = "IND"
    OTH = "OTH"


COALITION_MEMBERS = frozenset({Party.LIB, Party.NAT})
MAJOR_PARTIES = frozenset({Party.ALP, Party.LIB, Party.NAT})
Bloc = Literal["ALP", "COALITION", "OTHERS"]


def bloc_of(party: Party) -> Bloc:
    if party == Party.ALP:
        return "ALP"
    if party in COALITION_MEMBERS:
        return "COALITION"
    return "OTHERS"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


def _close(a: float, b: float, tol: float = PCT_TOLERANCE) -> bool:
    return abs(a - b) <= tol


# =============================================================================
# Provenance
# =============================================================================
class SourceRecord(_Model):
    """One retrieved artefact. The raw bytes live at ``raw_path`` with ``sha256``."""

    source_id: SourceId
    description: str = Field(min_length=10)
    publisher: str = Field(min_length=2)
    url: HttpUrl
    acquisition: Literal["http", "operator_file"]
    retrieved_at: AwareDatetime
    sha256: Sha256
    raw_path: RepoPath
    http_status: int | None = Field(default=None, ge=100, le=599)
    revision_id: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _http_ok(self) -> SourceRecord:
        if self.acquisition == "http" and self.http_status != 200:
            raise ValueError("HTTP-acquired sources must record a 200 status")
        return self


class InputFile(_Model):
    path: RepoPath
    sha256: Sha256


class Provenance(_Model):
    generated_at: AwareDatetime
    generator: str = Field(min_length=3)
    pipeline_version: str
    git_commit: str | None = Field(default=None, pattern=r"^[0-9a-f]{7,40}$")
    sources: list[SourceRecord] = Field(min_length=1)
    inputs: list[InputFile] = Field(default_factory=list)

    @field_validator("sources")
    @classmethod
    def _unique_sources(cls, v: list[SourceRecord]) -> list[SourceRecord]:
        ids = [s.source_id for s in v]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate source_id in provenance")
        return v


class CuratedProvenance(_Model):
    """For small hand-curated files (regions, by-elections). Every entry also
    carries its own source URL."""

    curated_by: str = Field(min_length=2)
    curated_at: AwareDatetime
    sources: list[HttpUrl] = Field(min_length=1)


# =============================================================================
# 2023 baseline (NSWEC)
# =============================================================================
class CandidateResult(_Model):
    name: str = Field(min_length=1)
    party_raw: str
    party: Party
    votes: int = Field(ge=0)
    pct: Pct

    @field_validator("party")
    @classmethod
    def _not_combined(cls, v: Party) -> Party:
        if v == Party.COALITION:
            raise ValueError("candidates stand as LIB or NAT, never combined COALITION")
        return v


class SeatBaseline(_Model):
    district: str = Field(min_length=2)
    formal_votes: int = Field(gt=0)
    primaries: list[CandidateResult] = Field(min_length=2)
    tcp: list[CandidateResult] = Field(min_length=2, max_length=2)
    tcp_total_votes: int = Field(gt=0)
    winner_name: str
    winner_party: Party
    margin_pct: float = Field(ge=0.0, le=50.0)
    contest: Literal["ALP_v_COALITION", "OTHER"]
    alp_tcp_pct: Pct | None

    @model_validator(mode="after")
    def _consistent(self) -> SeatBaseline:
        if sum(c.votes for c in self.primaries) != self.formal_votes:
            raise ValueError(f"{self.district}: candidate primaries do not sum to formal votes")
        for c in self.primaries:
            if not _close(c.pct, 100 * c.votes / self.formal_votes):
                raise ValueError(f"{self.district}: primary pct mismatch for {c.name}")
        if sum(c.votes for c in self.tcp) != self.tcp_total_votes:
            raise ValueError(f"{self.district}: 2CP votes do not sum to tcp_total_votes")
        if self.tcp_total_votes > self.formal_votes:
            raise ValueError(f"{self.district}: 2CP total exceeds formal votes")
        for c in self.tcp:
            if not _close(c.pct, 100 * c.votes / self.tcp_total_votes):
                raise ValueError(f"{self.district}: 2CP pct mismatch for {c.name}")
        a, b = self.tcp
        if a.name == b.name:
            raise ValueError(f"{self.district}: 2CP candidates must differ")
        primary_names = {c.name for c in self.primaries}
        if not {a.name, b.name} <= primary_names:
            raise ValueError(f"{self.district}: 2CP candidates not found among primaries")
        if a.votes == b.votes:
            raise ValueError(f"{self.district}: 2CP tie requires human review")
        win = a if a.votes > b.votes else b
        if (win.name, win.party) != (self.winner_name, self.winner_party):
            raise ValueError(f"{self.district}: winner does not match 2CP count")
        if not _close(self.margin_pct, win.pct - 50):
            raise ValueError(f"{self.district}: margin inconsistent with 2CP")
        parties = {a.party, b.party}
        classic = Party.ALP in parties and len(parties - {Party.ALP} - COALITION_MEMBERS) == 0 and len(parties) == 2
        if classic != (self.contest == "ALP_v_COALITION"):
            raise ValueError(f"{self.district}: contest classification inconsistent")
        if classic:
            alp = a if a.party == Party.ALP else b
            if self.alp_tcp_pct is None or not _close(self.alp_tcp_pct, alp.pct):
                raise ValueError(f"{self.district}: alp_tcp_pct inconsistent")
        elif self.alp_tcp_pct is not None:
            raise ValueError(f"{self.district}: alp_tcp_pct only applies to ALP-v-Coalition contests")
        return self


class PartyTotal(_Model):
    votes: int = Field(ge=0)
    pct: Pct


class StatewideTpp(_Model):
    alp_pct: Pct
    coalition_pct: Pct
    method: Literal["derived_classic_seats", "published_figure"]
    seats_included: int = Field(ge=0, le=TOTAL_SEATS)
    alp_votes: int | None = Field(default=None, ge=0)
    coalition_votes: int | None = Field(default=None, ge=0)
    source_url: HttpUrl | None = None
    note: str = Field(min_length=10)

    @model_validator(mode="after")
    def _check(self) -> StatewideTpp:
        if not _close(self.alp_pct + self.coalition_pct, 100.0, 0.01):
            raise ValueError("statewide 2PP must sum to 100")
        if self.method == "published_figure" and self.source_url is None:
            raise ValueError("a published statewide 2PP needs a source_url")
        if self.method == "derived_classic_seats" and (self.alp_votes is None or self.coalition_votes is None):
            raise ValueError("derived statewide 2PP needs vote totals")
        return self


class Baseline2023(_Model):
    schema_version: Literal["1.0.0"]
    election: Literal["2023 New South Wales state election"]
    election_date: date
    chamber: Literal["Legislative Assembly"]
    total_seats: Literal[93]
    seats: list[SeatBaseline] = Field(min_length=TOTAL_SEATS, max_length=TOTAL_SEATS)
    statewide_primary: dict[Party, PartyTotal]
    statewide_tpp: StatewideTpp
    provenance: Provenance

    @model_validator(mode="after")
    def _check(self) -> Baseline2023:
        if self.election_date != BASELINE_ELECTION_DATE:
            raise ValueError("baseline election date must be 2023-03-25")
        names = [s.district for s in self.seats]
        if len(set(names)) != TOTAL_SEATS:
            raise ValueError("baseline must contain 93 unique districts")
        if names != sorted(names):
            raise ValueError("seats must be sorted by district")
        totals: dict[Party, int] = {}
        for s in self.seats:
            for c in s.primaries:
                totals[c.party] = totals.get(c.party, 0) + c.votes
        if {p: t.votes for p, t in self.statewide_primary.items()} != totals:
            raise ValueError("statewide_primary does not equal the sum of seat primaries")
        return self


# =============================================================================
# Opinion polls
# =============================================================================
def pollster_key(pollster: str) -> str:
    """Normalise 'Resolve Strategic/SMH' and 'Resolve Strategic' to one house."""
    head = pollster.split("/")[0].split("(")[0].split(" for ")[0]
    return "".join(ch for ch in head.lower() if ch.isalnum())


def compute_poll_id(pollster: str, start: date, end: date, tpp_alp: float, tpp_coalition: float) -> str:
    raw = f"{pollster_key(pollster)}|{start.isoformat()}|{end.isoformat()}|{tpp_alp:.2f}|{tpp_coalition:.2f}"
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


_AGGREGATOR_HOSTS = ("wikipedia.org", "wikimedia.org", "wikiwand.com")


class RegionalTpp(_Model):
    region: str = Field(min_length=2)
    alp_pct: Pct
    coalition_pct: Pct
    sample_size: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _sum(self) -> RegionalTpp:
        if abs(self.alp_pct + self.coalition_pct - 100) > 1.0:
            raise ValueError("regional 2PP must sum to 100 (±1 rounding)")
        return self


class AggregatorRef(_Model):
    source_id: SourceId  # must match a SourceRecord in PollsFile.provenance
    table_index: int = Field(ge=0)
    row_index: int = Field(ge=0)


class Poll(_Model):
    poll_id: str = Field(pattern=r"^[0-9a-f]{16}$")
    pollster: str = Field(min_length=2)
    fieldwork_start: date
    fieldwork_end: date
    publication_date: date | None = None
    sample_size: int = Field(ge=100)
    primary: dict[Party, Pct]
    coalition_primary_derived: bool
    tpp_alp: Pct
    tpp_coalition: Pct
    regional_tpp: list[RegionalTpp] = Field(default_factory=list)
    source_url: HttpUrl
    additional_source_urls: list[HttpUrl] = Field(default_factory=list)
    aggregator: AggregatorRef
    first_seen_at: AwareDatetime

    @field_validator("pollster")
    @classmethod
    def _real_pollster(cls, v: str) -> str:
        if "election" in v.lower():
            raise ValueError("election-result rows are not polls")
        return v

    @field_validator("source_url")
    @classmethod
    def _original_source(cls, v: HttpUrl) -> HttpUrl:
        host = (urlparse(str(v)).hostname or "").lower()
        if any(host == h or host.endswith("." + h) for h in _AGGREGATOR_HOSTS):
            raise ValueError("source_url must be the original publication, not an aggregator")
        return v

    @model_validator(mode="after")
    def _check(self) -> Poll:
        if self.fieldwork_end < self.fieldwork_start:
            raise ValueError("fieldwork_end precedes fieldwork_start")
        if self.fieldwork_start <= BASELINE_ELECTION_DATE:
            raise ValueError("poll fieldwork must start after the 2023 election")
        if self.fieldwork_end > datetime.now(timezone.utc).date():
            raise ValueError("fieldwork_end is in the future")
        if self.publication_date is not None and self.fieldwork_end > self.publication_date:
            raise ValueError("fieldwork_end is after publication_date")
        if abs(self.tpp_alp + self.tpp_coalition - 100) > 1.0:
            raise ValueError("2PP must sum to 100 (±1 rounding)")
        if Party.ALP not in self.primary or Party.COALITION not in self.primary:
            raise ValueError("primary vote must include ALP and COALITION")
        if Party.LIB in self.primary and Party.NAT in self.primary:
            if not _close(self.primary[Party.COALITION], self.primary[Party.LIB] + self.primary[Party.NAT], 0.01):
                raise ValueError("COALITION primary must equal LIB + NAT")
        parts = sum(v for p, v in self.primary.items() if p not in COALITION_MEMBERS)
        if parts > 103:
            raise ValueError("primary votes exceed 100% beyond rounding")
        if Party.OTH in self.primary and parts < 97:
            raise ValueError("primary votes incl. OTH fall short of 100% beyond rounding")
        expected = compute_poll_id(self.pollster, self.fieldwork_start, self.fieldwork_end, self.tpp_alp, self.tpp_coalition)
        if self.poll_id != expected:
            raise ValueError("poll_id does not match content hash")
        return self


class PollsFile(_Model):
    schema_version: Literal["1.0.0"]
    polls: list[Poll] = Field(min_length=1)
    provenance: Provenance

    @model_validator(mode="after")
    def _check(self) -> PollsFile:
        ids = [p.poll_id for p in self.polls]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate poll_id")
        releases = [(pollster_key(p.pollster), p.fieldwork_end, p.sample_size) for p in self.polls]
        if len(releases) != len(set(releases)):
            raise ValueError("duplicate poll release (pollster, fieldwork_end, sample_size)")
        order = [(p.fieldwork_end, p.poll_id) for p in self.polls]
        if order != sorted(order):
            raise ValueError("polls must be sorted by (fieldwork_end, poll_id)")
        known = {s.source_id for s in self.provenance.sources}
        missing = {p.aggregator.source_id for p in self.polls} - known
        if missing:
            raise ValueError(f"polls reference unknown sources: {sorted(missing)}")
        return self


# =============================================================================
# Optional curated inputs
# =============================================================================
class RegionMap(_Model):
    schema_version: Literal["1.0.0"]
    districts: dict[str, str]
    provenance: CuratedProvenance

    @field_validator("districts")
    @classmethod
    def _all_seats(cls, v: dict[str, str]) -> dict[str, str]:
        if len(v) != TOTAL_SEATS:
            raise ValueError("region map must assign all 93 districts")
        return v


class SeatChange(_Model):
    district: str
    effective_date: date
    kind: Literal["by_election", "party_change"]
    new_holder_name: str = Field(min_length=2)
    new_holder_party: Party
    by_election_margin_pct: float | None = Field(default=None, ge=0.0, le=50.0)
    by_election_primary: dict[Party, Pct] | None = None
    note: str | None = None
    source_url: HttpUrl

    @field_validator("new_holder_party")
    @classmethod
    def _not_combined(cls, v: Party) -> Party:
        if v == Party.COALITION:
            raise ValueError("use LIB or NAT")
        return v


class SeatChangesFile(_Model):
    schema_version: Literal["1.0.0"]
    changes: list[SeatChange]
    provenance: CuratedProvenance


# =============================================================================
# Predictions
# =============================================================================
class ModelParameters(_Model):
    half_life_days: float = Field(gt=0)
    lookback_days: int = Field(gt=0)
    sample_size_reference: int = Field(gt=0)
    sample_size_cap: int = Field(gt=0)
    pollster_repeat_weighting: Literal["inverse_sqrt_count"]
    swing_method: Literal["uniform", "regional", "primary_preference_flow"]
    tie_rule: Literal["retain_current_holder"]
    preference_flows: dict[str, dict[str, float]] = Field(default_factory=dict)


class PrimaryAggregate(_Model):
    as_of: date
    alp_pct: Pct
    coalition_pct: Pct
    grn_pct: Pct
    onp_pct: Pct
    oth_pct: Pct
    n_polls: int = Field(ge=1)

    @model_validator(mode="after")
    def _sum_100(self) -> PrimaryAggregate:
        total = self.alp_pct + self.coalition_pct + self.grn_pct + self.onp_pct + self.oth_pct
        if abs(total - 100.0) > 0.1:
            raise ValueError(f"primary aggregate must sum to 100.0% (±0.1%), got {total:.4f}%")
        return self


class PollWeight(_Model):
    poll_id: str
    pollster: str
    fieldwork_end: date
    weight: float = Field(ge=0.0, le=1.0)
    source_url: HttpUrl


class TppAggregate(_Model):
    as_of: date
    alp_pct: Pct
    coalition_pct: Pct
    standard_error: float = Field(ge=0.0)
    n_polls: int = Field(ge=1)
    effective_sample_size: float = Field(gt=0)


class TrendPoint(_Model):
    date: date
    alp_pct: Pct
    coalition_pct: Pct
    n_polls: int = Field(ge=1)


class SwingSummary(_Model):
    baseline_alp_tpp: Pct
    baseline_method: Literal["derived_classic_seats", "published_figure"]
    statewide_swing_to_alp: float
    regional_swing_to_alp: dict[str, float] = Field(default_factory=dict)
    primary_swing: dict[Party, float] = Field(default_factory=dict)


class SeatProjection(_Model):
    district: str
    region: str | None
    contest_2023: Literal["ALP_v_COALITION", "OTHER"]
    winner_2023_party: Party
    winner_2023_name: str
    margin_2023_pct: float
    current_holder_party: Party
    current_holder_name: str
    holder_role: str | None = None
    holder_change_source: HttpUrl | None
    alp_tcp_2023: Pct | None
    swing_basis: Literal["statewide", "regional", "primary_2cp", "none"]
    applied_swing_to_alp: float | None
    alp_tcp_projected: Pct | None
    projected_tcp_pair: str
    projected_runner_up: Party
    projected_winner: Party
    projected_winner_tcp_pct: Pct
    projected_margin_pct: float
    projected_primaries: dict[Party, Pct] = Field(default_factory=dict)
    method: Literal["swing_applied", "primary_preference_flow", "retained_non_classic"]
    projected_change: bool


class BlocRange(_Model):
    low: int = Field(ge=0, le=TOTAL_SEATS)
    central: int = Field(ge=0, le=TOTAL_SEATS)
    high: int = Field(ge=0, le=TOTAL_SEATS)

    @model_validator(mode="after")
    def _ordered(self) -> BlocRange:
        if not self.low <= self.central <= self.high:
            raise ValueError("range must satisfy low <= central <= high")
        return self


class MajorityStatus(_Model):
    threshold: Literal[47]
    outcome: Literal["ALP majority", "Coalition majority", "Hung parliament"]
    largest_bloc: Bloc
    largest_bloc_seats: int


class Predictions(_Model):
    schema_version: Literal["1.0.0"]
    election_date: date
    total_seats: Literal[93]
    majority_threshold: Literal[47]
    aggregate: TppAggregate
    primary_aggregate: PrimaryAggregate
    swing: SwingSummary
    seat_totals: dict[Party, int]
    bloc_totals: dict[Bloc, int]
    bloc_ranges: dict[Bloc, BlocRange]
    majority: MajorityStatus
    seats: list[SeatProjection] = Field(min_length=TOTAL_SEATS, max_length=TOTAL_SEATS)
    trend: list[TrendPoint] = Field(min_length=1)
    poll_weights: list[PollWeight] = Field(min_length=1)
    parameters: ModelParameters
    limitations: list[str] = Field(min_length=1)
    provenance: Provenance

    @model_validator(mode="after")
    def _check(self) -> Predictions:
        if self.election_date != TARGET_ELECTION_DATE:
            raise ValueError(f"election_date must be {TARGET_ELECTION_DATE.isoformat()}")
        if self.majority_threshold != MAJORITY_THRESHOLD:
            raise ValueError("majority threshold must be 47")
        if Party.COALITION in self.seat_totals:
            raise ValueError("seat_totals are per party; use bloc_totals for the Coalition")
        counts: dict[Party, int] = {}
        blocs: dict[str, int] = {"ALP": 0, "COALITION": 0, "OTHERS": 0}
        for s in self.seats:
            counts[s.projected_winner] = counts.get(s.projected_winner, 0) + 1
            blocs[bloc_of(s.projected_winner)] += 1
        if counts != {p: n for p, n in self.seat_totals.items() if n}:
            raise ValueError("seat_totals do not match seat projections")
        if dict(self.bloc_totals) != blocs:
            raise ValueError("bloc_totals do not match seat projections")
        for bloc, rng in self.bloc_ranges.items():
            if rng.central != blocs[bloc]:
                raise ValueError("bloc range central value must equal bloc total")
        if len({s.district for s in self.seats}) != TOTAL_SEATS:
            raise ValueError("predictions must cover 93 unique districts")
        return self


VERIFIED_FILE_MODELS: dict[str, type[BaseModel]] = {
    "baseline_2023.json": Baseline2023,
    "polls.json": PollsFile,
    "predictions.json": Predictions,
    "regions.json": RegionMap,
    "seat_changes.json": SeatChangesFile,
}


def _export(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for filename, model in VERIFIED_FILE_MODELS.items():
        target = out_dir / filename.replace(".json", ".schema.json")
        target.write_text(json.dumps(model.model_json_schema(), indent=2) + "\n", encoding="utf-8")
        print(f"wrote {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, required=True, help="directory for JSON Schema files")
    _export(parser.parse_args().export)
