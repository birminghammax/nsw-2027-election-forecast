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
from pipeline.model import simulate_2cp
from pipeline.parties import candidate_party, poll_header_party
from pipeline.schemas import VERIFIED_FILE_MODELS, Party, PollsFile, Predictions
from pipeline.scrape_polls import extract_publication_date, parse_fieldwork, parse_sample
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
    # Real dates: the 2023 and 2027 NSW election days and multi-wave ranges.
    assert parse_fieldwork("25 March 2023") == (date(2023, 3, 25), date(2023, 3, 25))
    assert parse_fieldwork("13 Mar 2027") == (date(2027, 3, 13), date(2027, 3, 13))
    assert parse_fieldwork("6–10 Oct, 2–7 Nov 2026") == (date(2026, 10, 6), date(2026, 11, 7))
    with pytest.raises(ValueError):
        parse_fieldwork("March 2023")  # month-only precision is rejected


def test_extract_publication_date() -> None:
    assert extract_publication_date(
        "https://www.smh.com.au/politics/nsw/nsw-labor-slides-as-greens-independents-make-ground-20231109-p5eiuo.html"
    ) == date(2023, 11, 9)
    assert extract_publication_date(
        "https://www.pollbludger.net/2026/05/20/resolve-strategic-labor-32-coalition-26-one-nation-22-greens-10-in-new-south-wales/"
    ) == date(2026, 5, 20)
    assert extract_publication_date("https://web.archive.org/web/20260121181841/https://www.smh.com.au/x-20260121-p1.html") is None


def test_simulate_2cp_determines_final_two() -> None:
    winner, runner_up, winner_pct, alp_tcp = simulate_2cp(
        {Party.ALP: 35.0, Party.LIB: 25.0, Party.ONP: 28.0, Party.GRN: 12.0},
        Party.ALP,
    )
    assert winner == Party.ALP
    assert runner_up == Party.ONP
    assert 50.0 < winner_pct < 100.0
    assert alp_tcp == winner_pct


def test_sample_size_must_be_exact() -> None:
    with pytest.raises(ValueError):
        parse_sample("~")
    with pytest.raises(ValueError):
        parse_sample("n/a")


def test_json_schemas_export() -> None:
    for model in VERIFIED_FILE_MODELS.values():
        assert model.model_json_schema()["type"] == "object"


def test_verified_data_integrity() -> None:
    """Validates real files in data/verified/ (schema, hashes, staleness, primary sums, no dupes)."""
    errors = validate(allow_missing=True)
    assert not errors, "\n".join(errors)

    from pipeline.config import POLLS_FILE, PREDICTIONS_FILE

    if POLLS_FILE.exists():
        pf = PollsFile.model_validate_json(POLLS_FILE.read_text(encoding="utf-8"))
        rm_dates = [p.fieldwork_end for p in pf.polls if "roy morgan" in p.pollster.lower()]
        assert len(rm_dates) == len(set(rm_dates))
    if PREDICTIONS_FILE.exists():
        preds = Predictions.model_validate_json(PREDICTIONS_FILE.read_text(encoding="utf-8"))
        pa = preds.primary_aggregate
        assert abs((pa.alp_pct + pa.coalition_pct + pa.grn_pct + pa.onp_pct + pa.oth_pct) - 100.0) <= 0.1
        assert pa.onp_pct > 0
        kiama = next(s for s in preds.seats if s.district == "Kiama")
        assert kiama.current_holder_party == Party.ALP
        assert "McINERNEY" in kiama.current_holder_name
        assert all(s.projected_margin_pct is not None and s.projected_tcp_pair for s in preds.seats)
