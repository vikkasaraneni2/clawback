"""Create the included review packet through the actual isolated OCR workflow."""

from datetime import date
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clawback.config import load_settings
from clawback.workflow import Workflow, Review, Upload
from clawback.packet import review_pdf, snapshot


def main():
    root = Path(__file__).resolve().parents[1]
    settings = load_settings()
    review = Review("fictional-example")
    for i, name in enumerate(["difference_bill.pdf", "difference_eob.pdf"]):
        review.uploads.append(Upload("example" + str(i), name, (settings.samples_dir / name).read_bytes(), 1))
    Workflow(settings, provider=None).run(review, as_of=date(2026, 12, 3))
    assert review.status == "done" and review.report.amount == 24800, review.error
    (root / "validation/example_review.pdf").write_bytes(review_pdf(review))
    (root / "validation/example_review.json").write_text(json.dumps(snapshot(review), indent=2) + "\n")
    print("Exported the fictional review packet with its original page evidence.")


if __name__ == "__main__":
    main()
