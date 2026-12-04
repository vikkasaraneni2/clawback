"""Red-team set from the 4 Dec 2026 live retest. Expected outcomes were written and frozen
BEFORE the engine change that addresses them, so this set starts as a measurement and becomes
a regression set once fixed. It is not unseen data: do not report it as a held-out score.

Amounts follow the held-out rule: excess = bill balance - max(EOB responsibility - patient paid, 0).
`expected_reason` is a substring the review must show (title, summary, check details or question
keys); a `title:` prefix means it must be in the headline title itself, because several of these
failures were a correct finding the user never saw.

Usage: python gen_d.py run_D_redteam_dec4
"""

import hashlib
import json
import sys
from pathlib import Path

import pymupdf as fitz

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)

HEAD = ["Provider: Harbor Family Practice", "Patient: Taylor Morgan", "Claim number: CLM-1042"]
ROWS = [("2026-10-12", "99213", 30000, 18000, 14400), ("2026-10-12", "85025", 12000, 6000, 1200)]


def m(c):
    return f"${c // 100:,}.{c % 100:02d}"


def bill(*, rows=ROWS, insurance=15600, adjustments=18000, paid=2000, balance=31200, tail=()):
    total = sum(r[2] for r in rows)
    out = ["@HARBOR FAMILY PRACTICE", "Fictional example for testing. No real patient information.", "@PATIENT BILL"]
    out += HEAD + ["Statement date: 2026-11-02", ""]
    out.append(["Service date", "Code", "Units", "Unit price", "Charge"])
    out += [[d, c, "1", m(b), m(b)] for d, c, b, _, _ in rows]
    out += ["", ("Total charges", m(total)), ("Insurance paid", m(insurance)), ("Adjustments", m(adjustments))]
    out += [("Patient payments", m(paid)), ("Balance due", m(balance)), "", "All amounts are in US dollars. Page 1 of 1."]
    return out + list(tail)


def eob_standard():
    out = ["@NORTHLINE HEALTH PLAN", "Fictional example for testing. No real patient information."]
    out += ["@EXPLANATION OF BENEFITS", "THIS IS NOT A BILL"] + HEAD
    out += ["Statement date: 2026-10-28", "Claim status: Final", "In-network provider", ""]
    out.append(["Service date", "Code", "Units", "Billed", "Allowed", "Plan paid", "You owe"])
    out += [[d, c, "1", m(b), m(a), m(p), m(a - p)] for d, c, b, a, p in ROWS]
    out += ["", ("Total charges", m(42000)), ("Total patient responsibility", m(8400))]
    return out + ["", "All amounts are in US dollars. Page 1 of 1."]


def eob_insurer_wording():
    """Wording seen on real statements: discount column, 'Amount You May Owe Provider', a totals row."""
    out = ["@NORTHLINE HEALTH PLAN", "EXPLANATION OF BENEFITS - THIS IS NOT A BILL"]
    out += ["Member: Taylor Morgan", "Claim #: CLM-1042", "Provider: Harbor Family Practice"]
    out += ["Statement date: 2026-10-28", "Claim status: Processed", "Network status: In-Network", ""]
    out.append(["Date of Svc", "Service Code", "Amount Billed", "Plan Discount", "Paid by Plan", "Amount You May Owe"])
    out += [[d, c, m(b), m(b - a), m(p), m(a - p)] for d, c, b, a, p in ROWS]
    out.append(["Claim Totals", "", m(42000), m(18000), m(15600), m(8400)])
    return out + ["", "Page 1 of 1"]


def eob_totals_only():
    out = ["@NORTHLINE HEALTH PLAN", "@EXPLANATION OF BENEFITS"] + HEAD
    out += ["Statement date: 2026-10-28", "Claim status: Final", "In-network provider", ""]
    out += [("Total billed", m(42000)), ("Paid by plan", m(15600)), ("Amount you may owe", m(8400))]
    return out + ["", "Page 1 of 1"]


def render(path, items):
    pdf = fitz.open()
    pg = pdf.new_page(width=612, height=792)
    y = 50
    for it in items:
        if isinstance(it, str):
            bold = it.startswith("@")
            if it.strip("@"):
                pg.insert_text((40, y), it.strip("@"), fontsize=13 if bold else 10, fontname="hebo" if bold else "helv")
            y += 20 if bold else 15
        elif isinstance(it, tuple):
            pg.insert_text((300, y), it[0], fontsize=10, fontname="helv")
            pg.insert_text((480, y), it[1], fontsize=10, fontname="helv")
            y += 15
        else:
            step = 520 / len(it)
            for i, cell in enumerate(it):
                pg.insert_text((40 + i * step, y), cell, fontsize=9, fontname="helv")
            y += 15
    pdf.save(path)
    pdf.close()


COUPON = "- - - - - - - - - - - - detach and return with payment - - - - - - - - - - - -"
DUP = [ROWS[0], ROWS[1], ROWS[0]]
CASES = [
    ("D00_control", "Sample pair rebuilt in this generator", bill(), eob_standard(), 24800, None),
    ("D01_coupon_same_amount", "Tear-off coupon repeating the balance must not break the bill",
     bill(tail=["", COUPON, "Harbor Family Practice, PO Box 100, Millbrook, MA 01999   Amount due: $312.00"]),
     eob_standard(), 24800, None),
    ("D02_coupon_conflict", "Coupon with a different amount: two balances, no amount",
     bill(tail=["", COUPON, "Harbor Family Practice, PO Box 100, Millbrook, MA 01999   Amount due: $290.00"]),
     eob_standard(), None, "two different"),
    ("D03_insurer_wording", "Discount column, 'Amount You May Owe', totals row", bill(), eob_insurer_wording(), 24800, None),
    ("D04_totals_only_eob", "Statement prints totals only: ask to confirm, do not call it unreadable",
     bill(), eob_totals_only(), None, "amounts_reviewed"),
    ("D05_insurance_credit_gap", "Balance agrees but the bill credits $44 more insurance than was paid",
     bill(insurance=20000, adjustments=13600, balance=6400), eob_standard(), 0, "title:insurance"),
    ("D06_underbilled", "Bill asks $50 when $64 remains: no excess, but the shortfall must be said",
     bill(balance=5000), eob_standard(), 0, "title:$14.00"),
    ("D07_duplicate_row", "Same service row twice on the bill, once on the statement",
     bill(rows=DUP, balance=36400), eob_standard(), None, "twice"),
    ("D08_clean_match", "Everything agrees: no findings beyond the match", bill(balance=6400), eob_standard(), 0, "title:balances match"),
]

manifest = []
for cid, desc, b, e, amount, reason in CASES:
    files = {"bill": f"{cid}_bill.pdf", "eob": f"{cid}_eob.pdf"}
    render(OUT / files["bill"], b)
    render(OUT / files["eob"], e)
    manifest.append(
        dict(id=cid, description=desc, expected_amount=amount, amount_any=False, expected_reason=reason, files=files,
             sha256={k: hashlib.sha256((OUT / v).read_bytes()).hexdigest() for k, v in files.items()})
    )
(OUT / "manifest.json").write_text(json.dumps(manifest, indent=1))
for x in manifest:
    print(x["id"], x["expected_amount"], x["expected_reason"])
