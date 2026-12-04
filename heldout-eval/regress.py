"""Run every paired-PDF case set through OCR and the engine, and snapshot what a user would see.

Usage: python regress.py <engine_dir> <out.json> [--baseline before.json]

<engine_dir> holds the `clawback` package to test (for the shipped engine:
heldout-eval/engine_patched_clawback copied as `clawback`). OCR uses the browser's settings
(read.js: scale min(2.8, 2300/longest side), Tesseract page mode 4, interword spaces kept) and
is cached by file digest, so a before/after diff isolates engine changes from OCR noise.

Each case records the amount, status, title, finding kinds and questions. With --baseline, every
case whose amount or status changed is listed; a change in amount must be explained before release.
"""

import hashlib
import io
import json
import sys
from datetime import date
from pathlib import Path

import pymupdf as fitz
import pytesseract
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
CACHE = Path(__file__).resolve().parent / ".ocr_cache"
AS_OF = date(2026, 12, 4)


def sets():
    """(set name, case id, bill path, eob path, expected cents or None, reason substring or None)."""
    out = []
    d = ROOT / "original-project/validation/challenges"
    for c in json.loads((d / "manifest.json").read_text()):
        names = [f["name"] for f in c["files"]]
        bill = next(n for n in names if "bill" in n)
        eob = next(n for n in names if n != bill)
        out.append(("challenges", c["id"], d / bill, d / eob, c["expected_amount"], c.get("expected_reason")))
    for run in ("run_A_original_labels", "run_B_patient_label", "run_C_fully_conforming", "run_D_redteam_dec4"):
        d = ROOT / "heldout-eval" / run
        if not (d / "manifest.json").exists():
            continue
        for c in json.loads((d / "manifest.json").read_text()):
            out.append(
                (run, c["id"], d / c["files"]["bill"], d / c["files"]["eob"], c["expected_amount"], c.get("expected_reason"))
            )
    d = ROOT / "website/dist/fixtures"
    for c in json.loads((d / "manifest.json").read_text())["cases"]:
        out.append(("fixtures", c["id"], d / c["bill"], d / c["eob"], c.get("expected_difference_cents"), None))
    return out


def ocr(path):
    """OCR lines as the browser builds them, cached by the file's digest."""
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    hit = CACHE / (digest + ".json")
    if hit.exists():
        return json.loads(hit.read_text())
    pdf, pages = fitz.open(path), []
    for n, page in enumerate(pdf):
        scale = min(2.8, 2300 / max(page.rect.width, page.rect.height))
        img = Image.open(io.BytesIO(page.get_pixmap(matrix=fitz.Matrix(scale, scale)).tobytes("png")))
        data = pytesseract.image_to_data(
            img, config="--psm 4 -c preserve_interword_spaces=1", output_type=pytesseract.Output.DICT
        )
        groups = {}
        for i, word in enumerate(data["text"]):
            if word.strip():
                groups.setdefault((data["block_num"][i], data["par_num"][i], data["line_num"][i]), []).append(i)
        for ids in groups.values():
            ids.sort(key=lambda i: data["left"][i])
            heights = sorted(data["height"][i] for i in ids)
            gap, text = 1.25 * heights[len(heights) // 2], ""
            for j, i in enumerate(ids):
                if j:
                    prev = ids[j - 1]
                    text += "   " if data["left"][i] - (data["left"][prev] + data["width"][prev]) > gap else " "
                text += data["text"][i]
            box = (
                min(data["left"][i] for i in ids) / img.width,
                min(data["top"][i] for i in ids) / img.height,
                max(data["left"][i] + data["width"][i] for i in ids) / img.width,
                max(data["top"][i] + data["height"][i] for i in ids) / img.height,
            )
            conf = sum(float(data["conf"][i]) for i in ids) / len(ids)
            pages.append({"page": n, "text": text.strip(), "bbox": box, "conf": conf})
    CACHE.mkdir(exist_ok=True)
    hit.write_text(json.dumps({"pages": len(pdf), "lines": pages}))
    return json.loads(hit.read_text())


def shows(reason, title, shown):
    """A `title:` reason must be in the headline title; any other reason anywhere the review shows it."""
    if reason is None:
        return True
    if reason.startswith("title:"):
        return reason[6:].lower() in title.lower()
    return reason.lower() in shown


def main():
    engine, out = sys.argv[1], Path(sys.argv[2])
    baseline = json.loads(Path(sys.argv[sys.argv.index("--baseline") + 1]).read_text()) if "--baseline" in sys.argv else None
    sys.path.insert(0, engine)
    from clawback.audit import audit
    from clawback.domain import Answers
    from clawback.ingest import IngestedDoc, OcrLine
    from clawback.reader import from_visible

    def document(path, index):
        o = ocr(path)
        lines = [OcrLine(x["page"], x["text"], tuple(x["bbox"]), x["conf"]) for x in o["lines"]]
        mean = sum(x.conf for x in lines) / max(1, len(lines))
        return from_visible(IngestedDoc(str(index), path.name, "pdf", o["pages"], lines=lines, mean_conf=mean))

    results = {}
    for group, case, bill, eob, expected, reason in sets():
        r = audit([document(bill, 0), document(eob, 1)], Answers(), as_of=AS_OF)
        shown = " ".join([r.title, r.summary, *[c.detail for c in r.checks], *[q.key for q in r.questions]]).lower()
        results[f"{group}/{case}"] = {
            "expected": expected,
            "amount": r.amount,
            "passed": r.amount == expected and shows(reason, r.title, shown),
            "wrong_amount": r.amount is not None and r.amount != expected,
            "status": r.status,
            "title": r.title,
            "findings": sorted(f.kind for f in r.findings),
            "questions": [q.key for q in r.questions],
        }
    out.write_text(json.dumps(results, indent=1, sort_keys=True))
    by_group = {}
    for key, v in results.items():
        g = by_group.setdefault(key.split("/")[0], [0, 0, 0])
        g[0] += v["passed"]
        g[1] += 1
        g[2] += v["wrong_amount"]
    for g, (p, n, wrong) in by_group.items():
        print(f"{g:24s} {p}/{n} passed   wrong amounts: {wrong}")
    if baseline:
        changed = [k for k in results if k in baseline and (results[k]["amount"], results[k]["status"]) != (baseline[k]["amount"], baseline[k]["status"])]
        print(f"\n{len(changed)} case(s) changed amount or status vs baseline:")
        for k in changed:
            b, a = baseline[k], results[k]
            print(f"  {k}: {b['amount']} {b['status']} -> {a['amount']} {a['status']} | {a['title']}")
        titles = [k for k in results if k in baseline and k not in changed and results[k]["title"] != baseline[k]["title"]]
        print(f"{len(titles)} case(s) changed only the headline title:")
        for k in titles:
            print(f"  {k}: {baseline[k]['title']!r} -> {results[k]['title']!r}")


if __name__ == "__main__":
    main()
