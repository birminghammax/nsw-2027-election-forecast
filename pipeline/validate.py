"""Validate everything in data/verified/ and its audit trail.

Checks
  * every known file validates against its Pydantic schema
  * every SourceRecord's raw snapshot exists and matches its SHA-256
  * predictions.json was computed from the current baseline/polls (input hashes)
  * predictions cover exactly the baseline districts and reference real polls
  * no unexpected files sit in data/verified/

Usage::

    python -m pipeline.validate [--allow-missing]
"""

from __future__ import annotations

import argparse
import sys

from pydantic import ValidationError

from .config import REPO_ROOT, VERIFIED_DIR
from .provenance import sha256_file
from .schemas import VERIFIED_FILE_MODELS, Baseline2023, PollsFile, Predictions, Provenance

REQUIRED = ("baseline_2023.json", "polls.json", "predictions.json")


def check_sources(name: str, prov: Provenance, errors: list[str]) -> None:
    for src in prov.sources:
        raw = REPO_ROOT / src.raw_path
        if not raw.exists():
            errors.append(f"{name}: raw snapshot missing for {src.source_id}: {src.raw_path}")
        elif sha256_file(raw) != src.sha256:
            errors.append(f"{name}: SHA-256 mismatch for {src.raw_path}")


def validate(allow_missing: bool = False) -> list[str]:
    errors: list[str] = []
    loaded: dict[str, object] = {}

    present = {p.name for p in VERIFIED_DIR.glob("*.json")} if VERIFIED_DIR.exists() else set()
    for unexpected in sorted(present - set(VERIFIED_FILE_MODELS)):
        errors.append(f"unexpected file data/verified/{unexpected} (no schema)")

    for name, model in VERIFIED_FILE_MODELS.items():
        path = VERIFIED_DIR / name
        if not path.exists():
            if name in REQUIRED and not allow_missing:
                errors.append(f"missing required file data/verified/{name}")
            continue
        try:
            loaded[name] = model.model_validate_json(path.read_text(encoding="utf-8"))
        except ValidationError as exc:
            errors.append(f"{name}: schema validation failed:\n{exc}")

    baseline = loaded.get("baseline_2023.json")
    polls = loaded.get("polls.json")
    preds = loaded.get("predictions.json")
    for name, obj in (("baseline_2023.json", baseline), ("polls.json", polls), ("predictions.json", preds)):
        if obj is not None:
            check_sources(name, obj.provenance, errors)  # type: ignore[attr-defined]

    if isinstance(preds, Predictions):
        for inp in preds.provenance.inputs:
            path = REPO_ROOT / inp.path
            if not path.exists():
                errors.append(f"predictions input {inp.path} no longer exists")
            elif sha256_file(path) != inp.sha256:
                errors.append(f"predictions.json is stale: {inp.path} changed since the model ran")
        if isinstance(baseline, Baseline2023):
            if {s.district for s in preds.seats} != {s.district for s in baseline.seats}:
                errors.append("predictions districts differ from baseline districts")
        if isinstance(polls, PollsFile):
            ids = {p.poll_id for p in polls.polls}
            unknown = [w.poll_id for w in preds.poll_weights if w.poll_id not in ids]
            if unknown:
                errors.append(f"predictions weight unknown polls: {unknown}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--allow-missing", action="store_true",
                        help="do not fail when required files have not been produced yet")
    args = parser.parse_args(argv)
    errors = validate(args.allow_missing)
    for e in errors:
        print(f"::error::{e}" if "\n" not in e else f"ERROR: {e}", file=sys.stderr)
    if errors:
        return 1
    print("data/verified: all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
