"""Every dollar on the bill against the insurance statement, not only the balance.

The headline amount answers one question: is the bill higher than what is left of the
patient's share? A bill can pass that test and still be wrong: it can credit an insurance
payment the plan never made, apply a smaller discount than the plan negotiated, or ask for
less than is owed (so another bill follows). Each of those is a named variance here, with
its dollar amount and its effect on the balance.

Nothing in this module changes the headline amount. It decides what the headline must also say.
"""

from __future__ import annotations

from dataclasses import dataclass

from clawback.domain import Document, Evidence, Finding
from clawback.textutil import fmt_money


@dataclass(frozen=True)
class Variance:
    key: str
    bill: int
    statement: int
    # Change to the bill's balance if billing used the statement's figure (positive: it would rise).
    balance_effect: int
    derived: bool = False

    @property
    def gap(self) -> int:
        return abs(self.bill - self.statement)


def _sum(values):
    """Total of values that are all present, or None if any is missing."""
    values = list(values)
    return sum(values) if values and all(v is not None for v in values) else None


def plan_paid(eobs: list[Document]) -> int | None:
    """What the insurer says it paid: its printed total, else every row's plan payment."""
    return _sum(e.insurance_paid if e.insurance_paid is not None else _sum(x.plan_paid for x in e.lines) for e in eobs)


def plan_discount(eobs: list[Document]) -> tuple[int | None, bool]:
    """The insurer's discount (billed minus allowed) and whether it was worked out rather than printed.

    Printed discount first; then billed minus the rows' allowed amounts; then, for a statement
    that prints only totals, billed minus plan paid minus patient share.
    """
    parts, derived = [], False
    for e in eobs:
        if e.adjustments is not None:
            parts.append(e.adjustments)
        elif e.total is not None and e.lines and all(
            None not in (x.allowed, x.plan_paid, x.responsibility) and x.allowed == x.plan_paid + x.responsibility
            for x in e.lines
        ):
            # Allowed amounts are used only where each row confirms them (plan paid plus your share):
            # a misread column must not become a discount the bill appears to have skipped.
            allowed = sum(x.allowed for x in e.lines)
            parts.append(e.total - allowed)
            derived = True
        elif None not in (e.total, plan_paid([e]), e.responsibility):
            parts.append(e.total - plan_paid([e]) - e.responsibility)
            derived = True
        else:
            return None, derived
    return _sum(parts), derived


def compare(bill: Document, eobs: list[Document]) -> list[Variance]:
    """Entries on the bill that differ from the statement. Only figures both documents show are compared."""
    out = []
    charges = _sum(e.total for e in eobs)
    if bill.total is not None and charges is not None and bill.total != charges:
        out.append(Variance("total", bill.total, charges, charges - bill.total))
    paid = plan_paid(eobs)
    if bill.insurance_paid is not None and paid is not None and bill.insurance_paid != paid:
        out.append(Variance("insurance_paid", bill.insurance_paid, paid, bill.insurance_paid - paid))
    discount, derived = plan_discount(eobs)
    if bill.adjustments is not None and discount is not None and bill.adjustments != discount:
        out.append(Variance("adjustments", bill.adjustments, discount, bill.adjustments - discount, derived))
    return out


_TITLES = {
    "total": "the bill's charges differ from the statement",
    "insurance_paid": "the bill's insurance payment differs from the statement",
    "adjustments": "the bill's discount differs from the insurer's",
}


def headline(v: Variance) -> str:
    """A clause that completes 'The balance agrees, but ...'."""
    return f"{_TITLES[v.key]} by {fmt_money(v.gap)}"


def explain(v: Variance) -> str:
    b, s = fmt_money(v.bill), fmt_money(v.statement)
    if v.key == "total":
        said = f"The bill lists {b} in charges; the statement lists {s}."
    elif v.key == "insurance_paid":
        said = f"The bill credits {b} from insurance; the statement says the plan paid {s}."
    else:
        how = " (worked out from the statement's billed, allowed and paid amounts)" if v.derived else ""
        said = f"The bill's adjustments are {b}; the insurer's discount is {s}{how}."
    if v.balance_effect > 0:
        effect = f" If billing corrects this, your balance could rise by {fmt_money(v.balance_effect)}."
    else:
        effect = f" Your balance may be {fmt_money(-v.balance_effect)} too high because of it."
    return said + effect


_ACTIONS = {
    "total": "Ask billing which services and charges were sent to your insurer.",
    "insurance_paid": "Ask billing which insurance payment is correct and for an updated ledger.",
    "adjustments": "Ask billing to apply the insurer's discount, or to explain the difference.",
}


def findings(variances: list[Variance], bill: Document) -> list[Finding]:
    field = {"total": "total", "insurance_paid": "insurance_paid", "adjustments": "adjustments"}
    return [
        Finding(
            id="ledger-" + v.key.replace("_", "-"),
            kind="ledger_" + v.key,
            level="review",
            title="An entry on the bill differs from the insurance statement",
            amount=v.gap,
            explanation=explain(v),
            evidence=[bill.evidence[field[v.key]]] if field[v.key] in bill.evidence else [],
            action=_ACTIONS[v.key],
            rule="Bill entries compared with the insurance statement",
        )
        for v in variances
    ]


def net_note(variances: list[Variance]) -> str:
    """Say when differences cancel out, so a correct balance is not mistaken for a correct ledger."""
    if len(variances) > 1 and sum(v.balance_effect for v in variances) == 0:
        return " Together these differences cancel out, so your balance is not affected, but the account record is inconsistent."
    return ""


def underbilled(bill_balance: int, remaining: int, evidence: list[Evidence]) -> Finding | None:
    """The bill asks for less than the insurer says is left to pay. Not an error to dispute, but
    the user should know that another bill may follow."""
    short = remaining - bill_balance
    if short <= 0:
        return None
    return Finding(
        id="underbilled",
        kind="underbilled",
        level="information",
        title="The bill asks for less than you owe",
        amount=short,
        explanation=(
            f"The insurance statement leaves {fmt_money(remaining)} for you to pay; the bill asks for "
            f"{fmt_money(bill_balance)}. The provider may send another bill for the remaining {fmt_money(short)}."
        ),
        evidence=evidence,
        action="Keep both statements. If another bill arrives, it should not exceed this remaining amount.",
        rule="Whole-claim document reconciliation",
    )
