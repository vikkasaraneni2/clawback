from datetime import date
import random
import pytest
from clawback.audit import audit
from clawback.domain import Answers, Line
from tests.cases import base, TODAY


def test_exact_balance_and_no_double_counting():
    r = audit(base(), as_of=TODAY)
    assert r.status == "ready" and r.amount == 24800
    assert r.reconciliation.remaining == 6400
    assert sum(f.level == "review" for f in r.findings) >= 1  # Same discrepancy also affects the bill's own arithmetic.
    assert "248.00" in r.letter and "496.00" not in r.letter


@pytest.mark.parametrize("balance", [0, 100, 6399, 6400, 6401, 1000000])
def test_cents_and_one_sided_difference(balance):
    r = audit(base(balance), as_of=TODAY)
    assert r.amount == max(0, balance - 6400)


@pytest.mark.parametrize(
    "field,value",
    [
        ("patient", "Someone Else"),
        ("provider", "Different Provider"),
        ("claim", "Another Claim"),
        ("member", "Another Member"),
    ],
)
def test_conflicting_identity_cannot_be_overridden(field, value):
    docs = base()
    setattr(docs[1].identity, field, value)
    r = audit(docs, Answers(same_claim=True), TODAY)
    assert r.status == "blocked" and r.amount is None


@pytest.mark.parametrize("mutation", ["date", "code", "units", "charge", "missing_row", "extra_row", "modifier"])
def test_different_or_partial_claim_cannot_set_amount(mutation):
    docs = base()
    e = docs[1]
    if mutation == "date":
        e.lines[0].date = date(2026, 9, 12)
    elif mutation == "code":
        e.lines[0].code = "93000"
    elif mutation == "units":
        e.lines[0].units = 2
    elif mutation == "charge":
        e.lines[0].charge += 1
    elif mutation == "missing_row":
        e.lines.pop()
    elif mutation == "extra_row":
        e.lines.append(e.lines[0].model_copy(update={"id": "extra"}))
    else:
        e.lines[0].modifiers = ["26"]
    r = audit(docs, Answers(same_claim=True), TODAY)
    assert r.amount is None and r.status == "blocked"


@pytest.mark.parametrize("status", ["pending", "denied"])
def test_pending_or_denied_cannot_be_confirmed_away(status):
    docs = base()
    docs[1].status = status
    r = audit(docs, Answers(final_eob=True), TODAY)
    assert r.amount is None


def test_ask_only_when_missing_then_resume():
    docs = base()
    docs[1].identity.claim = ""
    r = audit(docs, as_of=TODAY)
    assert r.amount is None and [q.key for q in r.questions] == ["same_claim"]
    r = audit(docs, Answers(same_claim=True), TODAY)
    assert r.amount == 24800 and r.reconciliation.assumptions


def test_unknown_network_or_status_require_context():
    docs = base()
    docs[1].network = "unknown"
    docs[1].status = "unknown"
    r = audit(docs, as_of=TODAY)
    assert {q.key for q in r.questions} == {"network", "final_eob"} and r.amount is None
    assert audit(docs, Answers(network="in", final_eob=True), TODAY).amount == 24800


def test_out_of_network_cannot_be_overridden():
    docs = base()
    docs[1].network = "out"
    assert audit(docs, Answers(network="in"), TODAY).amount is None


@pytest.mark.parametrize(
    "mutation",
    [
        "incomplete",
        "prior_balance",
        "eob_newer",
        "future_date",
        "missing_balance",
        "bad_total",
        "bad_eob_total",
        "negative_currency",
        "duplicate_file",
    ],
)
def test_common_explanations_suspend_comparison(mutation):
    docs = base()
    b, e = docs
    if mutation == "incomplete":
        b.complete = False
    elif mutation == "prior_balance":
        b.prior_balance = 100
    elif mutation == "eob_newer":
        e.date = date(2026, 11, 3)
    elif mutation == "future_date":
        b.lines[0].date = e.lines[0].date = date(2027, 1, 1)
    elif mutation == "missing_balance":
        b.balance = None
    elif mutation == "bad_total":
        b.total += 100
    elif mutation == "bad_eob_total":
        e.responsibility += 100
    elif mutation == "negative_currency":
        e.currency = "CAD"
    else:
        b.sha256 = e.sha256 = "same-document"
    assert audit(docs, Answers(amounts_reviewed=True), TODAY).amount is None


def test_missing_payments_is_not_assumed_zero():
    docs = base()
    docs[0].patient_paid = None
    r = audit(docs, as_of=TODAY)
    assert r.amount is None and "patient_paid" in [q.key for q in r.questions]
    r = audit(docs, Answers(payments_confirmed=True, patient_paid=2000), TODAY)
    assert r.amount == 24800


def test_legitimate_repeat_never_adds_money():
    docs = base(6400)
    b, e = docs
    b.lines.append(b.lines[1].model_copy(update={"id": "b3"}))
    b.total += 12000
    e.lines.append(e.lines[1].model_copy(update={"id": "e3", "responsibility": 0}))
    e.total += 12000
    r = audit(docs, as_of=TODAY)
    assert r.amount == 0
    repeated = [f for f in r.findings if f.kind == "repeat_service"]
    assert len(repeated) == 1 and repeated[0].level == "review" and repeated[0].amount is None


def test_multiple_bills_do_not_silently_select_the_first():
    docs = base()
    docs.append(docs[0].model_copy(update={"id": "other"}))
    assert audit(docs, as_of=TODAY).status == "blocked"


def test_two_insurer_statements_same_claim_rejected():
    docs = base()
    docs.append(docs[1].model_copy(update={"id": "new-version"}))
    assert audit(docs, as_of=TODAY).amount is None


def test_unreviewed_reading_is_not_silently_fixed():
    docs = base()
    docs[0].issues = ["Low confidence in a digit."]
    assert audit(docs, as_of=TODAY).amount is None
    assert audit(docs, Answers(amounts_reviewed=True), TODAY).amount == 24800


def test_order_invariance():
    docs = base()
    wanted = audit(docs, as_of=TODAY).amount
    docs[0].lines.reverse()
    docs[1].lines.reverse()
    docs.reverse()
    assert audit(docs, as_of=TODAY).amount == wanted


def test_unknown_code_is_not_a_reason_to_invent_rules():
    docs = base()
    docs[0].lines[0].code = docs[1].lines[0].code = "99999"
    r = audit(docs, as_of=TODAY)
    assert r.amount == 24800 and not any("Medicare" in f.rule for f in r.findings)


def test_public_cms_eob_example_arithmetic():
    # Source: CMS publication 11819, revised May 2022. Public educational example;
    # paired provider balance below is synthetic, not a real patient bill.
    docs = base()
    b, e = docs
    for d in docs:
        d.total = 40660
        d.lines = [
            Line(
                id=d.id + "1",
                date=date(2022, 3, 20),
                description="Medical care A",
                charge=3160,
                responsibility=0 if d.kind == "eob" else None,
            ),
            Line(
                id=d.id + "2",
                date=date(2022, 3, 20),
                description="Medical care B",
                charge=37500,
                responsibility=3500 if d.kind == "eob" else None,
            ),
        ]
    e.responsibility = 3500
    b.patient_paid = 1000
    b.balance = 5000
    assert audit(docs, as_of=TODAY).amount == 2500


def test_randomized_exact_balance_oracle():
    rng = random.Random(814723)
    for _ in range(1000):
        docs = base()
        b, e = docs
        parts = [rng.randrange(0, 100000), rng.randrange(0, 100000)]
        for row, pr in zip(e.lines, parts):
            row.responsibility = pr
        e.responsibility = sum(parts)
        paid = rng.randrange(0, sum(parts) + 10000)
        b.patient_paid = paid
        b.balance = rng.randrange(0, 300000)
        expected = max(0, b.balance - max(0, sum(parts) - paid))
        r = audit(docs, as_of=TODAY)
        assert r.amount == expected and r.reconciliation.difference == expected


def test_exact_reversal_is_removed_before_matching():
    docs = base(6400)
    b, e = docs
    b.lines.extend(
        [
            b.lines[1].model_copy(update={"id": "repeat"}),
            b.lines[1].model_copy(update={"id": "credit", "charge": -12000, "unit_price": -12000}),
        ]
    )
    r = audit(docs, as_of=TODAY)
    assert r.amount == 0 and not any(f.kind == "repeat_service" for f in r.findings)


def test_many_to_one_rows_preserve_whole_claim_math():
    docs = base()
    b, e = docs
    b.lines[0].units = 2
    b.lines[0].charge = 60000
    b.lines[0].unit_price = 30000
    b.total += 30000
    e.lines.append(e.lines[0].model_copy(update={"id": "e3", "responsibility": 0}))
    e.total += 30000
    assert audit(docs, as_of=TODAY).amount == 24800


@pytest.mark.parametrize("document_index", [0, 1])
def test_future_statement_dates_withhold_amount(document_index):
    docs = base()
    docs[document_index].date = date(2030, 1, 1)
    report = audit(docs, as_of=TODAY)
    assert report.amount is None
    assert any(f.kind == "statement_date" for f in report.findings)


@pytest.mark.parametrize("document_index", [0, 1])
def test_missing_statement_dates_withhold_amount(document_index):
    docs = base()
    docs[document_index].date = None
    assert audit(docs, as_of=TODAY).amount is None
