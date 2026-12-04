import random
from datetime import date

import pytest

from cases import TODAY, base
from clawback import ledger
from clawback.agent_reader import read
from clawback.audit import audit
from clawback.domain import Answers, Line
from clawback.ingest import IngestedDoc, OcrLine


def kinds(report):
    return sorted(f.kind for f in report.findings)


def test_clean_documents_have_no_ledger_findings():
    r = audit(base(balance=6400), as_of=TODAY)
    assert (r.amount, r.title) == (0, "Balances match.")
    assert not [f for f in r.findings if f.kind.startswith("ledger_") or f.kind == "underbilled"]
    assert r.letter == ""
    assert next(c for c in r.checks if c.key == "ledger").status == "passed"


def test_an_overcharge_is_unchanged_by_the_ledger():
    r = audit(base(), as_of=TODAY)
    assert r.amount == 24800 and r.title == "$248.00 needs an explanation"
    assert not [f for f in r.findings if f.kind.startswith("ledger_")]


@pytest.mark.parametrize(
    "field, value, key, effect",
    [
        ("insurance_paid", 20000, "insurance_paid", 4400),  # credits $44 more than the plan paid
        ("insurance_paid", 10000, "insurance_paid", -5600),  # credits less: balance too high
        ("adjustments", 13600, "adjustments", -4400),  # smaller discount than the insurer's
        ("total", 45000, "total", -3000),
    ],
)
def test_one_changed_entry_gives_exactly_one_variance(field, value, key, effect):
    bill, eob = base()
    setattr(bill, field, value)
    (v,) = ledger.compare(bill, [eob])
    assert (v.key, v.balance_effect, v.gap) == (key, effect, abs(effect))


def test_offsetting_entries_are_named_and_said_to_cancel():
    # The bill credits $44 too much insurance and $44 too little discount: the balance is right, the ledger is not.
    r = audit(base(balance=6400, insurance_paid=20000, adjustments=13600), as_of=TODAY)
    assert r.amount == 0
    assert r.title.startswith("Balances match, but") and "insurance payment" in r.title and "discount" in r.title
    assert "cancel out" in r.summary
    assert kinds(r) == ["ledger_adjustments", "ledger_insurance_paid"]
    assert "$200.00" in r.letter and "$156.00" in r.letter


def test_an_entry_difference_is_added_to_an_overcharge_without_changing_it():
    r = audit(base(balance=35600, insurance_paid=11200, adjustments=18000), as_of=TODAY)
    assert r.amount == 29200
    assert "Separately, the bill's insurance payment differs" in r.summary


def test_underbilling_is_stated_with_its_cause():
    # A consistent bill can only ask for less than is owed if its credits differ from the statement,
    # so the shortfall and the entry behind it are named together.
    r = audit(base(balance=5000, insurance_paid=17000), as_of=TODAY)
    assert r.amount == 0
    assert r.title == (
        "No excess balance, but the bill asks for $14.00 less than you owe "
        "and the bill's insurance payment differs from the statement by $14.00"
    )
    short = next(f for f in r.findings if f.kind == "underbilled")
    assert (short.amount, short.level) == (1400, "information")
    # The letter asks about the entry, never for the shortfall to be billed.
    assert "insurance payment" in r.letter and "less than you owe" not in r.letter


def test_underbilling_alone_drafts_no_letter():
    bill, eob = base(balance=5000)
    bill.insurance_paid = bill.adjustments = None  # credits not printed: only the balance is compared
    r = audit([bill, eob], as_of=TODAY)
    assert r.title == "No excess balance, but the bill asks for $14.00 less than you owe"
    assert r.letter == ""


def test_misread_allowed_column_is_not_used_as_a_discount():
    # Rows whose "allowed" does not equal plan paid + your share are not trusted; the totals are.
    bill, eob = base()
    eob.lines[0].allowed = 12000
    assert ledger.compare(bill, [eob]) == []


def test_totals_only_statement_is_compared_after_confirmation():
    bill, eob = base()
    eob.lines = []
    eob.insurance_paid = 15600
    eob.issues = ["This statement lists totals only, so individual services were not compared. Confirm the amounts."]
    r = audit([bill, eob], as_of=TODAY)
    assert r.amount is None and r.status == "needs_review"
    (q,) = r.questions
    assert q.key == "amounts_reviewed" and "totals only" in q.detail
    assert audit([bill, eob], Answers(amounts_reviewed=True), as_of=TODAY).amount == 24800


def test_totals_only_statement_with_a_different_total_is_not_compared():
    bill, eob = base()
    eob.lines, eob.total = [], 41000
    assert audit([bill, eob], Answers(amounts_reviewed=True), as_of=TODAY).amount is None


def test_repeated_row_is_named_as_billed_twice():
    row = dict(date=date(2026, 10, 12), code="99213", charge=30000, unit_price=30000)
    lines = [Line(id="b1", **row), Line(id="b2", date=date(2026, 10, 12), code="85025", charge=12000, unit_price=12000), Line(id="b3", **row)]
    r = audit(base(balance=61200, bill_lines=lines), as_of=TODAY)
    assert r.amount is None
    assert r.title == "The bill lists a service more times than the insurance statement"
    assert "99213 on 2026-10-12 ($300.00) is billed twice; the statement lists it once" in r.summary
    assert "units" not in r.summary


def test_repeat_modifier_is_not_called_a_repeated_charge():
    row = dict(date=date(2026, 10, 12), code="99213", charge=30000, unit_price=30000, modifiers=["76"])
    lines = [Line(id="b1", **row), Line(id="b2", date=date(2026, 10, 12), code="85025", charge=12000, unit_price=12000), Line(id="b3", **row)]
    r = audit(base(balance=61200, bill_lines=lines), as_of=TODAY)
    assert "billed twice" not in r.summary


def test_confirmation_question_names_the_readings_to_check():
    bill, eob = base()
    eob.issues = ["At least one summary amount is difficult to read. Check the extracted numbers."]
    (q,) = audit([bill, eob], as_of=TODAY).questions
    assert q.detail.startswith("Insurance statement: At least one summary amount is difficult to read")


def test_headline_amount_never_changes():
    """Whatever the bill's credits say, the amount is the held-out rule: balance - max(share - paid, 0)."""
    rng = random.Random(4)
    for _ in range(200):
        insurance, discount, balance = rng.randrange(0, 42001, 100), rng.randrange(0, 42001, 100), rng.randrange(0, 60001, 100)
        r = audit(base(balance=balance, insurance_paid=insurance, adjustments=discount), as_of=TODAY)
        assert r.amount == max(balance - 6400, 0)


# The agent reader: what the browser's model returns for a page, checked against the page.

def page(text):
    lines = [OcrLine(0, t, (0, i / 40, 1, (i + 1) / 40), 95.0) for i, t in enumerate(text.splitlines())]
    return IngestedDoc("1", "eob.pdf", "pdf", 1, lines=lines, mean_conf=95.0)


INSURER = """NORTHLINE HEALTH PLAN
EXPLANATION OF BENEFITS - THIS IS NOT A BILL
Member: Taylor Morgan   Claim #: CLM-1042   Provider: Harbor Family Practice
Claim status: Processed   Network status: In-Network
Date of Svc   Service Code   Amount Billed   {col}   Paid by Plan   Amount You May Owe Provider
10/12/2026   99213   $300.00   $120.00   $144.00   $36.00
10/12/2026   85025   $120.00   $60.00   $12.00   $48.00"""

FORM = {
    "kind": "eob", "patient": "Taylor Morgan", "claim_number": "CLM-1042", "provider": "Harbor Family Practice",
    "claim_status": "final", "network": "in", "amounts": [],
    "rows": [
        {"line": 5, "date": "10/12/2026", "code": "99213", "billed": "$300.00", "allowed": "$120.00", "plan_paid": "$144.00", "your_share": "$36.00"},
        {"line": 6, "date": "10/12/2026", "code": "85025", "billed": "$120.00", "allowed": "$60.00", "plan_paid": "$12.00", "your_share": "$48.00"},
    ],
}


def test_agent_discount_column_is_read_as_a_discount():
    d = read(page(INSURER.format(col="Plan Discount")), FORM)
    assert [x.allowed for x in d.lines] == [18000, 6000]
    assert d.responsibility == 8400
    assert not any("doesn't add up" in i for i in d.issues)


def test_agent_column_without_a_discount_heading_is_not_reinterpreted():
    d = read(page(INSURER.format(col="Allowed")), FORM)
    assert [x.allowed for x in d.lines] == [12000, 6000]
    assert any("doesn't add up" in i for i in d.issues)


def test_agent_totals_only_statement_keeps_its_checked_totals():
    text = """NORTHLINE HEALTH PLAN
EXPLANATION OF BENEFITS
Patient: Taylor Morgan   Claim number: CLM-1042   Claim status: Final
The provider billed $420.00. Your plan paid $156.00.
You may owe the provider $84.00 for this claim."""
    form = {"kind": "eob", "patient": "Taylor Morgan", "claim_number": "CLM-1042", "claim_status": "final", "rows": [],
            "amounts": [{"field": "total_billed", "line": 3, "text": "$420.00"}, {"field": "insurance_paid", "line": 3, "text": "$156.00"},
                        {"field": "patient_responsibility", "line": 4, "text": "$84.00"}]}
    d = read(page(text), form)
    assert (d.kind, d.total, d.insurance_paid, d.responsibility, d.lines) == ("eob", 42000, 15600, 8400, [])
    assert any("totals only" in i for i in d.issues)


def test_agent_amount_not_on_its_line_is_still_dropped():
    form = dict(FORM, rows=[dict(FORM["rows"][0], your_share="$84.00")])
    d = read(page(INSURER.format(col="Plan Discount")), form)
    assert all(x.responsibility != 8400 for x in d.lines)
