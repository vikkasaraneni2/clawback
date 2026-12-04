from datetime import date

from clawback.domain import Document, Evidence, Identity, Line

TODAY = date(2026, 12, 4)


def source(doc, text):
    return Evidence(doc_id=doc, page=0, bbox=(0.1, 0.2, 0.8, 0.3), text=text)


def base(balance=31200, insurance_paid=15600, adjustments=18000, patient_paid=2000, bill_lines=None):
    """The $248 sample: $420 billed, plan paid $156, discount $180, patient share $84, $20 paid."""
    identity = Identity(patient="Taylor Morgan", provider="Harbor Practice", claim="C-1042", member="M-1283")
    bill = Document(
        id="bill",
        filename="bill.pdf",
        kind="bill",
        identity=identity.model_copy(),
        date=date(2026, 11, 2),
        total=sum(x.charge for x in bill_lines) if bill_lines else 42000,
        balance=balance,
        insurance_paid=insurance_paid,
        adjustments=adjustments,
        patient_paid=patient_paid,
        evidence={
            "balance": source("bill", f"Balance due {balance / 100:.2f}"),
            "patient_paid": source("bill", "Patient payments 20.00"),
            "insurance_paid": source("bill", "Insurance paid"),
        },
        lines=bill_lines
        or [
            Line(id="b1", date=date(2026, 10, 12), code="99213", charge=30000, unit_price=30000),
            Line(id="b2", date=date(2026, 10, 12), code="85025", charge=12000, unit_price=12000),
        ],
    )
    eob = Document(
        id="eob",
        filename="eob.pdf",
        kind="eob",
        identity=identity.model_copy(),
        date=date(2026, 10, 28),
        network="in",
        status="final",
        total=42000,
        responsibility=8400,
        evidence={"responsibility": source("eob", "Total patient responsibility 84.00")},
        lines=[
            Line(id="e1", date=date(2026, 10, 12), code="99213", charge=30000, allowed=18000, plan_paid=14400, responsibility=3600),
            Line(id="e2", date=date(2026, 10, 12), code="85025", charge=12000, allowed=6000, plan_paid=1200, responsibility=4800),
        ],
    )
    return [bill, eob]
