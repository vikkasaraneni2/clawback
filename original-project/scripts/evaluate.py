"""Run the frozen document challenge set with real local OCR and exact labels."""

from pathlib import Path
import argparse
from datetime import date
import hashlib
import json
import platform
import statistics
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clawback.config import load_settings
from clawback.audit import audit
from clawback.reader import read_document

ROOT = Path(__file__).resolve().parents[1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", default="validation/challenge_latest.json")
    args = p.parse_args()
    output = ROOT / args.output
    if output.exists():
        raise SystemExit("Choose a new output filename to preserve the previous run.")
    folder = ROOT / "validation/challenges"
    manifest = json.loads((folder / "manifest.json").read_text())
    results = []
    settings = load_settings()
    for item in manifest:
        start = time.monotonic()
        docs = []
        for i, f in enumerate(item["files"]):
            data = (folder / f["name"]).read_bytes()
            assert hashlib.sha256(data).hexdigest() == f["sha256"]
            doc, _ = read_document(data, f["name"], settings, f"doc{i}")
            docs.append(doc)
        report = audit(docs, as_of=date(2026, 12, 3))
        reason = item["expected_reason"]
        text = " ".join(
            [report.title, report.summary, *[c.detail for c in report.checks], *[q.key for q in report.questions]]
        ).lower()
        amount_ok = report.amount == item["expected_amount"]
        reason_ok = reason is None or reason in text
        # Deliberately simple ablation: subtract the EOB total from the bill,
        # omitting linkage, claim status, payments and completeness gates.
        bills = [d for d in docs if d.kind == "bill"]
        eobs = [d for d in docs if d.kind == "eob"]
        naive = (
            max(bills[0].balance - sum(e.responsibility or 0 for e in eobs), 0)
            if bills and eobs and bills[0].balance is not None
            else None
        )
        result = {
            "id": item["id"],
            "expected_amount": item["expected_amount"],
            "actual_amount": report.amount,
            "expected_reason": reason,
            "reason_ok": reason_ok,
            "passed": amount_ok and reason_ok,
            "status": report.status,
            "elapsed_s": round(time.monotonic() - start, 3),
            "naive_subtraction_amount": naive,
            "naive_exact": naive == item["expected_amount"],
            "report": report.model_dump(mode="json"),
            "documents": [d.model_dump(mode="json") for d in docs],
        }
        results.append(result)
        print(item["id"], "PASS" if result["passed"] else "FAIL", report.amount, report.summary, flush=True)
    durations = sorted(x["elapsed_s"] for x in results)
    payload = {
        "scope": "Local OCR and deterministic document review; no model calls; internally authored synthetic cases",
        "as_of": "2026-12-03",
        "python": platform.python_version(),
        "case_count": len(results),
        "passed": sum(x["passed"] for x in results),
        "unsupported_amount_count": sum(
            x["actual_amount"] is not None and x["expected_amount"] is None for x in results
        ),
        "median_seconds": round(statistics.median(durations), 3),
        "max_seconds": max(durations),
        "naive_exact_count": sum(x["naive_exact"] for x in results),
        "llm_calls": 0,
        "results": results,
    }
    output.write_text(json.dumps(payload, indent=2) + "\n")
    print("Saved", output.name, payload["passed"], "/", len(results), flush=True)
    return 0 if payload["passed"] == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
