"""The agent's reading of a page, checked against the page before the engine uses it.

The model fills in the review form and names the line each value came from. Nothing it
says is trusted on its own: an amount is used only if that exact amount is printed on the
line it names, and dates, codes and identifiers must be printed on the page. Anything that
fails is dropped and flagged, so the user is asked instead of shown a wrong number.
"""

from __future__ import annotations
import re
from clawback.domain import Document, Identity, Line
from clawback.ingest import IngestedDoc
from clawback.reader import ev, from_visible, page_amounts
from clawback.textutil import clean_display, find_dates, find_money, fmt_money, is_valid_code, looks_like_injection

FIELDS = {
    "total_billed": "total",
    "amount_due": "balance",
    "insurance_paid": "insurance_paid",
    "adjustments": "adjustments",
    "patient_paid": "patient_paid",
    "patient_responsibility": "responsibility",
    "prior_balance": "prior_balance",
}
NON_NEGATIVE = {"insurance_paid", "patient_paid", "responsibility"}
CHECK = "Check the extracted numbers against your pages."


def squash(value) -> str:
    return re.sub(r"\s+", "", str(value or "")).casefold()


def amount_on_line(lines, n, copied):
    """Cents for an amount the agent copied, only if exactly that amount is printed on line n."""
    if not copied or not isinstance(n, int) or not 0 <= n < len(lines) or looks_like_injection(lines[n].text):
        return None
    wanted = find_money(copied)
    if len(wanted) != 1:
        return None
    cents = wanted[0][2]
    return cents if any(c == cents for _, _, c in find_money(lines[n].text)) else None


def from_agent(visible: IngestedDoc, form: dict) -> Document:
    lines, page = visible.lines, squash(visible.text)
    kind = form.get("kind") if form.get("kind") in ("bill", "eob") else "unknown"
    d = Document(id=visible.doc_id, filename=visible.filename, kind=kind)
    dropped = 0

    def printed(value, limit=120):
        return clean_display(value, limit) if value and squash(value) in page else ""

    d.identity = Identity(
        patient=printed(form.get("patient")),
        member=printed(form.get("member_id"), 40),
        claim=printed(form.get("claim_number"), 40),
        account=printed(form.get("account_number"), 40),
        provider=printed(form.get("provider")),
    )
    if printed(form.get("statement_date")) and find_dates(form["statement_date"]):
        d.date = find_dates(form["statement_date"])[0][2]

    # Summary amounts: each must be printed on the line the agent named.
    seen: dict[str, list] = {}
    for a in form.get("amounts") or []:
        field = FIELDS.get(a.get("field"))
        cents = amount_on_line(lines, a.get("line"), a.get("text"))
        if field is None:
            continue
        if cents is None:
            dropped += 1
            continue
        seen.setdefault(field, []).append((cents, lines[a["line"]]))
    who, ask = ("insurance statement", "your insurer") if kind == "eob" else ("bill", "billing")
    for field, values in seen.items():
        distinct = sorted({c for c, _ in values})
        if len(distinct) > 1:
            word = {"balance": "balances", "total": "total charges", "responsibility": "patient responsibility amounts"}.get(
                field, field.replace("_", " ") + " amounts"
            )
            shown = " and ".join(fmt_money(v) for v in distinct[:3])
            d.issues.append(f"Your {who} shows two different {word}, {shown}. Ask {ask} which one is current.")
        cents, line = values[0]
        if field in NON_NEGATIVE and cents < 0:
            d.issues.append(f"A negative {field.replace('_', ' ')} needs manual review.")
            continue
        setattr(d, field, cents)
        d.evidence[field] = ev(d.id, line)

    # Service rows: every copied amount, code and date must be on the page, one row per printed line.
    used = set()
    for r in form.get("rows") or []:
        n = r.get("line")
        if not isinstance(n, int) or not 0 <= n < len(lines) or n in used or looks_like_injection(lines[n].text):
            dropped += 1
            continue
        line = lines[n]
        money = {k: amount_on_line(lines, n, r.get(k)) for k in ("billed", "allowed", "plan_paid", "your_share", "unit_price")}
        if any(r.get(k) and money[k] is None for k in money):
            dropped += 1
            continue
        code = (r.get("code") or "").strip().upper()
        if code and (not is_valid_code(code) or not re.search(rf"(?<![\w]){re.escape(code)}(?![\w])", line.text, re.I)):
            dropped += 1
            continue
        date = find_dates(r.get("date") or "")
        date = date[0][2] if date and squash(r["date"]) in page else None
        units = r.get("units") if isinstance(r.get("units"), int) and 1 <= r["units"] <= 9999 else 1
        if units != 1 and not re.search(rf"(?<![\d.,$]){units}(?![\d.,])", line.text):
            dropped += 1
            continue
        if any(money[k] is not None and money[k] < 0 for k in ("allowed", "plan_paid", "your_share")):
            dropped += 1
            continue
        charge = money["billed"]
        if kind == "bill" and charge is None:
            dropped += 1
            continue
        used.add(n)
        d.lines.append(
            Line(
                id=f"{d.id}:A{len(d.lines) + 1}",
                date=date,
                code=code,
                description=clean_display(r.get("description") or "", 150),
                units=units,
                charge=charge or 0,
                unit_price=money["unit_price"],
                allowed=money["allowed"],
                plan_paid=money["plan_paid"],
                responsibility=money["your_share"],
                evidence=ev(d.id, line),
            )
        )
        if line.conf < 75:
            d.issues.append("At least one service row is difficult to read. " + CHECK)

    discount_as_allowed(d, visible)
    if dropped:
        d.issues.append(f"{dropped} reading(s) could not be confirmed on the page and were left out. " + CHECK)

    text = visible.text
    if re.search(r"\b(?:EUR|GBP|CAD|AUD|HKD|CNY)\b|[€£¥]", text):
        d.currency = "OTHER"
        d.issues.append("The document uses a currency outside the supported US-dollar scope.")
    if re.search(r"\b(?:corrected|revised|reprocessed|superseded)\s+(?:claim|statement|bill)\b", text, re.I):
        d.issues.append("This is a revised statement. Confirm that every uploaded document is the latest version.")
    counts = [int(m.group(1)) for m in re.finditer(r"\bpage\s+\d+\s*(?:of|/)\s*(\d+)\b", text, re.I)]
    if counts and max(counts) > visible.page_count:
        d.complete = False
        d.issues.append(f"The {who} says it has {max(counts)} pages, but only {visible.page_count} were uploaded. Upload every page and review again.")

    if kind == "eob":
        # The agent's status and network are used only when the page's own words support them.
        status = form.get("claim_status")
        if re.search(r"\b(?:pending|in\s+process|not\s+yet\s+processed)\b", text, re.I):
            d.status = "pending"
        elif status == "denied" or re.search(r"\b(?:claim\s+denied|denied\s+claim|claim\s+status\s*:\s*denied)\b", text, re.I):
            d.status = "denied"
        elif status == "final" and re.search(r"\b(?:paid|processed|final|finalized|approved)\b", text, re.I):
            d.status = "final"
        if form.get("network") == "out" or re.search(r"out[\s-]of[\s-]network|non[\s-]?participating", text, re.I):
            d.network = "out"
        elif form.get("network") == "in" and re.search(r"in[\s-]network|participating|preferred\s+provider", text, re.I):
            d.network = "in"
        if d.responsibility is None and d.lines and all(x.responsibility is not None for x in d.lines):
            d.responsibility = sum(x.responsibility for x in d.lines)
        if d.total is None and d.lines:
            d.total = sum(x.charge for x in d.lines)
    if kind == "bill" and (d.total is None or d.balance is None):
        d.issues.append("The statement total or current balance was not read. Review the missing amount.")
    if not d.lines:
        d.complete = False
    d.issues = list(dict.fromkeys(d.issues))
    d.page_amounts = page_amounts(visible, d.id)
    return d


def discount_as_allowed(d: Document, visible: IngestedDoc) -> None:
    """The form has no discount field, so a "Plan Discount" column arrives as the allowed amount.
    Read it as a discount only when the page names one and every row's arithmetic says so
    (billed minus the value equals plan paid plus your share); then check each row as usual."""
    rows = [x for x in d.lines if None not in (x.allowed, x.plan_paid, x.responsibility)]
    if (
        d.kind == "eob"
        and rows
        and len(rows) == len(d.lines)
        and re.search(r"discount|savings", visible.text, re.I)
        and all(x.charge - x.allowed == x.plan_paid + x.responsibility for x in rows)
        and not all(x.allowed == x.plan_paid + x.responsibility for x in rows)
    ):
        for x in rows:
            x.allowed = x.charge - x.allowed
    if d.kind == "eob" and any(x.allowed != x.plan_paid + x.responsibility for x in rows):
        d.issues.append("An insurance row doesn't add up: plan paid plus your share differs from the allowed amount. " + CHECK)


def read(visible: IngestedDoc, form: dict | None) -> Document:
    """Use the agent's checked reading when it found service rows, or a statement's printed totals;
    otherwise the built-in rules."""
    if form:
        try:
            d = from_agent(visible, form)
            if d.lines:
                return d
            if d.kind == "eob" and d.total is not None and d.responsibility is not None:
                # Totals-only statement (a summary box or a sentence): each amount is already checked
                # against its line. The linker compares it by claim and total billed; the user confirms it.
                d.complete = True
                d.issues.append("This statement lists totals only, so individual services were not compared. Confirm the amounts.")
                return d
        except Exception:
            pass
    return from_visible(visible)
