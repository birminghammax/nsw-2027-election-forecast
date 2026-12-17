"""Pipeline tests.

ZERO SYNTHETIC DATA: these tests contain no fabricated polls, results or vote
counts. They check (a) statutory constants, (b) safety gates, (c) label/format
parsing using real party names and real election dates, and (d) the integrity
of whatever real verified data exists in data/verified/.
"""

from __future__ import annotations

from datetime import date

import pytest

from pipeline.config import MAJORITY_THRESHOLD, TARGET_ELECTION_DATE, TOTAL_SEATS, SourceConfig, SourceNotConfirmedError
from pipeline.parties import candidate_party, poll_header_party
from pipeline.schemas import VERIFIED_FILE_MODELS, Party
from pipeline.scrape_polls import parse_fieldwork, parse_sample
from pipeline.validate import validate


def test_statutory_constants() -> None:
    assert TOTAL_SEATS == 93
    assert MAJORITY_THRESHOLD == 47
    assert TARGET_ELECTION_DATE == date(2027, 3, 13)


def test_unconfirmed_source_is_refused() -> None:
    with pytest.raises(SourceNotConfirmedError):
        SourceConfig("test", {"url": "https://elections.nsw.gov.au/", "confirmed": False}).require_confirmed()


def test_confirmed_source_without_url_is_refused() -> None:
    with pytest.raises(SourceNotConfirmedError):
        SourceConfig("test", {"url": "", "confirmed": True}).require_confirmed()


@pytest.mark.parametrize(
    ("label", "party"),
    [
        ("Labor", Party.ALP),
        ("Liberal", Party.LIB),
        ("The Nationals", Party.NAT),
        ("The Greens", Party.GRN),
        ("Pauline Hanson's One Nation", Party.ONP),
        ("Shooters, Fishers and Farmers Party", Party.SFF),
        ("Liberal Democrats", Party.OTH),
        ("Independent", Party.IND),
    ],
)
def test_candidate_party_labels(label: str, party: Party) -> None:
    assert candidate_party(label) == party


def test_poll_header_labels() -> None:
    assert poll_header_party("L/NP") == Party.COALITION
    assert poll_header_party("ALP") == Party.ALP
    assert poll_header_party("Sample size") is None


def test_fieldwork_parsing_uses_day_precision() -> None:
    # Real dates: the 2023 and 2027 NSW election days.
    assert parse_fieldwork("25 March 2023") == (date(2023, 3, 25), date(2023, 3, 25))
    assert parse_fieldwork("13 Mar 2027") == (date(2027, 3, 13), date(2027, 3, 13))
    with pytest.raises(ValueError):
        parse_fieldwork("March 2023")  # month-only precision is rejected


def test_sample_size_must_be_exact() -> None:
    with pytest.raises(ValueError):
        parse_sample("~")
    with pytest.raises(ValueError):
        parse_sample("n/a")


def test_json_schemas_export() -> None:
    for model in VERIFIED_FILE_MODELS.values():
        assert model.model_json_schema()["type"] == "object"


def test_verified_data_integrity() -> None:
    """Validates real files in data/verified/ (schema, hashes, staleness)."""
    errors = validate(allow_missing=True)
    assert not errors, "\n".join(errors)
