"""Build a portable review packet from the exact reviewed snapshot."""

from __future__ import annotations
import pymupdf as fitz
from clawback.textutil import fmt_money


def snapshot(s):
    return {
        "schema": "clawback.review.v2",
        "fingerprint": s.fingerprint(),
        "revision": s.revision,
        "report": s.report.model_dump(mode="json"),
        "documents": [u.document.model_dump(mode="json") for u in s.uploads if u.document],
        "answers": s.answers.model_dump(mode="json"),
        "edits": s.edits,
        "execution": {
            "mode": s.mode,
            "llm_calls": s.llm_calls,
            "input_tokens": s.tokens_in,
            "output_tokens": s.tokens_out,
            "elapsed_seconds": s.elapsed_s,
        },
    }


def review_pdf(s):
    pdf = fitz.open()
    page = None
    y = 0

    def new_page(title):
        nonlocal page, y
        page = pdf.new_page(width=612, height=792)
        page.insert_text((44, 42), "CLAWBACK / BILL REVIEW", fontsize=10, color=(0.1, 0.32, 0.27))
        page.insert_text((44, 77), title, fontsize=19, fontname="hebo")
        page.draw_line((44, 91), (568, 91), color=(0.8, 0.84, 0.83), width=0.6)
        y = 115

    def write(text, bold=False):
        nonlocal y
        text = (
            text.replace("’", "'")
            .replace("‘", "'")
            .replace("“", '"')
            .replace("”", '"')
            .replace("—", "-")
            .replace("×", "x")
        )
        font = "hebo" if bold else "helv"

        def wrap(para):
            lines, current = [], ""
            for word in para.split():
                candidate = (current + " " + word).strip()
                if fitz.get_text_length(candidate, fontname=font, fontsize=10.5) <= 524:
                    current = candidate
                    continue
                if current:
                    lines.append(current)
                current = ""
                for char in word:
                    if fitz.get_text_length(current + char, fontname=font, fontsize=10.5) > 524:
                        lines.append(current)
                        current = ""
                    current += char
            return lines + [current]

        for para in text.split("\n"):
            for line in wrap(para):
                if y > 730:
                    new_page("Review continued")
                page.insert_text(
                    (44, y), line, fontsize=10.5, fontname="hebo" if bold else "helv", color=(0.12, 0.16, 0.15)
                )
                y += 15
            y += 4

    r = s.report
    new_page("Your billing review")
    write(r.title, True)
    write(r.summary)
    if r.reconciliation:
        c = r.reconciliation
        write("Balance comparison", True)
        for label, value in [
            ("Insurer patient responsibility", c.eob_responsibility),
            ("Payments already made", c.patient_paid),
            ("Remaining patient share", c.remaining),
            ("Current provider bill", c.bill_balance),
            ("Difference to explain", c.difference),
        ]:
            write(f"{label}: {fmt_money(value)}")
        for assumption in c.assumptions:
            write(assumption)
    if s.edits:
        write("Corrections made during this review", True)
        for edit in s.edits:

            def display(value):
                if edit["field"] not in {"date", "units"}:
                    try:
                        return fmt_money(int(value))
                    except (ValueError, TypeError):
                        return value
                return value

            filename = next((u.filename for u in s.uploads if u.id == edit["doc_id"]), edit["doc_id"])
            write(
                f"{filename}: {edit['field'].replace('_', ' ')} changed from {display(edit['before'])} to {display(edit['after'])} by the user."
            )
    write("Next step", True)
    write(r.next_action)
    for f in r.findings:
        write(f.title, True)
        write(f.explanation)
        write(f.action)
    for q in r.questions:
        write("Unresolved: " + q.title)
    write("Scope", True)
    for limitation in r.limitations:
        write(limitation)
    write("Sources", True)
    for source in r.reference_sources:
        write(source["title"] + "\n" + source["url"])
    if s.draft:
        new_page("Draft billing inquiry")
        write("Review the recipient, account details and wording before using this draft.")
        write(s.draft.text)
    for u in s.uploads:
        for pno, png in enumerate(u.preview):
            image = fitz.Pixmap(png)
            page = pdf.new_page(width=612, height=792)
            page.insert_text((36, 30), f"{u.filename[:70]} / page {pno + 1}", fontsize=10)
            region = fitz.Rect(36, 48, 576, 748)
            scale = min(region.width / image.width, region.height / image.height)
            box = fitz.Rect(36, 48, 36 + image.width * scale, 48 + image.height * scale)
            page.insert_image(box, stream=png)
            for finding in r.findings:
                for e in finding.evidence:
                    if e.doc_id == u.id and e.page == pno:
                        x0, y0, x1, y1 = e.bbox
                        rect = fitz.Rect(
                            box.x0 + x0 * box.width,
                            box.y0 + y0 * box.height,
                            box.x0 + x1 * box.width,
                            box.y0 + y1 * box.height,
                        )
                        page.draw_rect(rect, color=(0.65, 0.35, 0.06), width=1.3)
            page.insert_text(
                (36, 768),
                "Outlined regions support findings. User corrections are listed in the review snapshot.",
                fontsize=8,
            )
    digest = s.fingerprint()[:16]
    for i, p in enumerate(pdf):
        p.insert_text(
            (44, 780),
            f"Review {digest}  |  {r.created_on.isoformat()}  |  {i + 1}/{len(pdf)}",
            fontsize=8,
            color=(0.4, 0.45, 0.43),
        )
    result = pdf.tobytes(deflate=True)
    pdf.close()
    return result
