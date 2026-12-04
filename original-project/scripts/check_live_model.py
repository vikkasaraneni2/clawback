"""Opt-in live validation. With no --live flag this reports pending and makes no calls."""

import argparse
from datetime import date
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clawback.config import load_settings
from clawback.llm import make_provider
from clawback.workflow import Workflow, Review, Upload


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--live", action="store_true", help="Make billable provider requests using your configured key."
    )
    parser.add_argument("--output", default="validation/live_model_run.json")
    args = parser.parse_args()
    if not args.live:
        print("PENDING: no live model test requested. No provider calls were made.")
        return 3
    settings = load_settings()
    provider = make_provider(settings)
    if provider is None:
        raise SystemExit("No provider is configured. Follow docs/OPERATIONS.md; do not put keys in project files.")
    root = Path(__file__).resolve().parents[1]
    destination = root / args.output
    if destination.exists():
        raise SystemExit("Choose a new output filename to preserve previous results.")
    expected = {
        "difference": 24800,
        "matches": 0,
        "wrong_visit": None,
        "confirm": None,
        "instructions": 24800,
        "wrong_patient": None,
    }
    rows = []
    for case in json.loads((settings.samples_dir / "manifest.json").read_text()):
        review = Review("live-validation-" + case["id"])
        for i, name in enumerate(case["files"]):
            review.uploads.append(Upload("doc" + str(i), name, (settings.samples_dir / name).read_bytes(), 1))
        Workflow(settings, provider).run(review, as_of=date(2026, 12, 3))
        passed = (
            review.status == "done"
            and review.mode == "model"
            and review.llm_calls > 0
            and review.report.amount == expected[case["id"]]
        )
        rows.append(
            {
                "id": case["id"],
                "passed": passed,
                "mode": review.mode,
                "llm_calls": review.llm_calls,
                "tokens_in": review.tokens_in,
                "tokens_out": review.tokens_out,
                "elapsed_s": review.elapsed_s,
                "actual_amount": review.report.amount if review.report else None,
                "expected_amount": expected[case["id"]],
            }
        )
        print(case["id"], "PASS" if passed else "FAIL", review.mode, flush=True)
    destination.write_text(
        json.dumps(
            {
                "provider": provider.name,
                "model": provider.model,
                "scope": "Built-in development cases with live model tool calls",
                "passed": sum(x["passed"] for x in rows),
                "cases": rows,
            },
            indent=2,
        )
        + "\n"
    )
    return 0 if all(x["passed"] for x in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
