"""Read visible document pixels; retain source locations and unresolved readings."""

from __future__ import annotations
import hashlib
import re
from types import SimpleNamespace
from clawback.domain import Document, Evidence, Identity, Line
from clawback.extract.parser import parse_document, PII_PATTERNS, EOB_COLUMNS, eob_summary_box, eob_summary_reconciles
from clawback.ingest import ingest, IngestedDoc
from clawback.textutil import find_money, find_dates, clean_display, fmt_money


class Codes:
    def code_exists(self, code):
        # No synthetic Medicare rules are loaded by this application.
        return False


_FIELDS = {
    "total": r"total\s+(?:charges?|billed)(?!\s+amount\s+allowed)|total\s+amount\s+billed",
    "balance": r"balance\s+due|amount\s+due|please\s+pay|patient\s+balance|total\s+due",
    "insurance_paid": r"insurance\s+(?:payments?|paid)|(?:plan|payer)\s+payments?|paid\s+by\s+(?:your\s+)?(?:plan|insurance)|total\s+plan\s+paid",
    "adjustments": r"(?:contractual\s+)?adjustments?|discounts?",
    "patient_paid": r"patient\s+payments?|payments?\s+received|you\s+paid",
    "responsibility": r"(?:total\s+)?(?:patient|member|your)\s+responsibility(?:\s+total)?|total\s+(?:you\s+owe|your\s+share)|amount\s+you\s+(?:may\s+)?owe(?:\s+(?:the\s+)?provider)?",
    "prior_balance": r"previous\s+balance|prior\s+balance|balance\s+brought\s+forward",
}

# Prefix of the guided-fallback issue; audit drops the issue once the user has supplied the numbers.
NEEDS_NUMBER = "We could not find"


def ev(doc_id, line):
    return Evidence(doc_id=doc_id, page=line.page, bbox=line.bbox, text=clean_display(line.text, 700))


def page_amounts(visible, doc_id, limit=400):
    """Every amount printed on the document, mapped to the first line that shows it."""
    out = {}
    for line in visible.lines:
        for _, _, cents in find_money(line.text):
            if abs(cents) not in out and len(out) < limit:
                out[abs(cents)] = ev(doc_id, line)
    return out


def explicit(doc, pattern):
    values = []
    for line in doc.lines:
        if re.search(pattern, line.text, re.I):
            money = find_money(line.text)
            if money and not find_dates(line.text):
                values.append((money[-1][2], ev(doc.doc_id, line)))
    return values


def read_document(data: bytes, filename: str, settings, doc_id: str):
    visible = ingest(data, filename, settings, doc_id)
    return from_visible(visible, hashlib.sha256(data).hexdigest()), visible


def from_visible(visible: IngestedDoc, digest: str = "") -> Document:
    parsed = parse_document(visible, Codes())
    text = visible.text
    obj = parsed.bill or parsed.eob or parsed.gfe
    identity = Identity(
        patient=parsed.pii.get("PATIENT_NAME", ""),
        member=parsed.pii.get("MEMBER_ID", ""),
        claim=parsed.pii.get("CLAIM_NUMBER", ""),
        account=parsed.pii.get("ACCOUNT_NUMBER", ""),
    )
    explicit_provider = None
    for ln in visible.lines:
        m = re.search(r"\b(?:rendering\s+provider|provider(?:\s+name)?)\s*:\s*(.+?)(?=\s{3,}|\s+Statement date\s*:|$)", ln.text, re.I)
        if m:
            explicit_provider = clean_display(m.group(1), 120)
        m = re.search(r"\bNPI\s*[:#]?\s*(\d{10})\b", ln.text, re.I)
        if m:
            identity.provider_npi = m.group(1)
    identity.provider = explicit_provider or (getattr(obj, "provider_name", "") if parsed.kind != "eob" else "")
    d = Document(id=visible.doc_id, filename=visible.filename, kind=parsed.kind, sha256=digest, identity=identity)
    if re.search(r"\b(?:EUR|GBP|CAD|AUD|HKD|CNY)\b|[€£¥]", text):
        d.currency = "OTHER"
        d.issues.append("The document uses a currency outside the supported US-dollar scope.")
    if re.search(r"\b(?:DD/MM|day/month|DD-MM)\b", text, re.I):
        d.issues.append("The document declares a non-US date format. Review its service dates.")
    if re.search(r"\b(?:corrected|revised|reprocessed|superseded)\s+(?:claim|statement|bill)\b", text, re.I):
        d.issues.append("This is a revised statement. Confirm that every uploaded document is the latest version.")
    counts = [int(m.group(1)) for m in re.finditer(r"\bpage\s+\d+\s*(?:of|/)\s*(\d+)\b", text, re.I)]
    if counts and max(counts) > visible.page_count:
        d.complete = False
        who = "insurance statement" if parsed.kind == "eob" else "bill" if parsed.kind == "bill" else "document"
        d.issues.append(
            f"The {who} says it has {max(counts)} pages, but only {visible.page_count} "
            f"{'page was' if visible.page_count == 1 else 'pages were'} uploaded. Upload every page and review again."
        )
    if obj is None:
        if re.search(r"patient\s+bill|billing\s+statement|itemized\s+(?:bill|statement)|invoice", text, re.I):
            d.kind = "bill"
            parsed.kind = "bill"
            obj = SimpleNamespace(lines=[])
        else:
            d.issues.append("No supported itemized table was read. Request an itemized bill or a clearer copy.")
            return d
    for old in obj.lines:
        prov = parsed.provenance.get(old.line_id)
        e = None
        if prov:
            matches = [ln for ln in visible.lines if ln.page == prov["page"] and ln.bbox == tuple(prov["bbox"])]
            if matches:
                e = ev(d.id, matches[0])
                if matches[0].conf < 75:
                    d.issues.append("At least one service row is difficult to read. Check the extracted numbers.")
        lid = d.id + ":" + old.line_id
        if parsed.kind == "bill":
            line = Line(
                id=lid,
                date=old.dos,
                code=old.code,
                description=old.description,
                modifiers=old.modifiers,
                units=old.units,
                charge=old.charge_cents,
                unit_price=old.unit_price_cents,
                evidence=e,
            )
        elif parsed.kind == "eob":
            line = Line(
                id=lid,
                date=old.dos,
                code=old.code,
                modifiers=old.modifiers,
                units=old.units,
                charge=old.billed_cents,
                allowed=old.allowed_cents,
                plan_paid=old.plan_paid_cents,
                responsibility=old.patient_resp_cents,
                evidence=e,
            )
        else:
            line = Line(id=lid, code=old.code, charge=old.estimate_cents, evidence=e)
        d.lines.append(line)
    recovered = 0
    used = {(x.evidence.page, x.evidence.bbox) for x in d.lines if x.evidence}
    order = []
    for ln in visible.lines:
        positions = [(m.start(), key) for key, pattern in EOB_COLUMNS if (m := pattern.search(ln.text))]
        if len(positions) >= 4:
            order = [key for _, key in sorted(positions)]
            break
    # Real patient documents often omit procedure codes. Exact descriptions,
    # service dates, quantities and charges can still establish claim linkage.
    for ln in visible.lines:
        if (ln.page, ln.bbox) in used:
            continue
        dates, amounts = find_dates(ln.text), find_money(ln.text)
        if (
            not dates
            or not amounts
            or re.search(r"total|balance|statement|payment|account|claim|patient", ln.text, re.I)
        ):
            continue
        desc = ln.text
        for start, end in sorted([(x, y) for x, y, _ in dates + amounts], reverse=True):
            desc = desc[:start] + " " + desc[end:]
        units = 1
        quantity = re.search(r"\b(\d{1,4})\s*$", desc)
        if quantity:
            units = int(quantity.group(1))
            desc = desc[: quantity.start()]
        desc = clean_display(desc, 150)
        if len(re.sub(r"[^A-Za-z]", "", desc)) < 3 or not 1 <= units <= 9999:
            continue
        values = [v for _, _, v in amounts]
        if d.kind == "bill" and len(values) in (1, 2):
            line = Line(
                id=d.id + ":U" + str(recovered + 1),
                date=dates[0][2],
                description=desc,
                units=units,
                charge=values[-1],
                unit_price=values[0] if len(values) == 2 else None,
                evidence=ev(d.id, ln),
            )
        elif d.kind == "eob" and len(values) == len(order) and "patient_resp_cents" in order:
            vals = dict(zip(order, values))
            line = Line(
                id=d.id + ":U" + str(recovered + 1),
                date=dates[0][2],
                description=desc,
                units=units,
                charge=vals.get("billed_cents", 0),
                responsibility=vals["patient_resp_cents"],
                plan_paid=vals.get("plan_paid_cents"),
                allowed=vals.get("allowed_cents"),
                evidence=ev(d.id, ln),
            )
        else:
            continue
        d.lines.append(line)
        recovered += 1
    # No automatic digit repair: a checksum failure may be the actual billing error.
    if parsed.repairs:
        d.issues.append(
            "An OCR interpretation needs confirmation; arithmetic was not used to silently change the bill."
        )
    if getattr(obj, "unreadable_rows", 0) > recovered:
        d.complete = False
        d.issues.append("Some service rows could not be read. Whole-bill comparisons are unavailable.")
    d.date = getattr(obj, "statement_date", None) or getattr(obj, "issue_date", None)
    for line in visible.lines:
        if re.search(r"statement\s+date|date\s+paid|processed\s+date|bill\s+date|date\s+processed|invoice\s+date|date\s+issued|issue\s+date|date\s+mailed|date\s+of\s+statement", line.text, re.I):
            dates = find_dates(line.text)
            if dates:
                d.date = dates[0][2]
                d.evidence["date"] = ev(d.id, line)
                break
    for field, pattern in _FIELDS.items():
        matches = explicit(visible, pattern)
        if matches:
            distinct = {v for v, _ in matches}
            if len(distinct) > 1:
                vals = sorted(distinct)
                shown = " and ".join(fmt_money(v) for v in vals[:3])
                who, ask = ("insurance statement", "your insurer") if parsed.kind == "eob" else ("bill", "billing")
                word = {"balance": "balances", "total": "total charges", "responsibility": "patient responsibility amounts"}.get(field, field.replace("_", " ") + " amounts")
                d.issues.append(f"Your {who} shows two different {word}, {shown}. Ask {ask} which one is current.")
            value, evidence = matches[-1]
            source = next((ln for ln in visible.lines if ln.page == evidence.page and ln.bbox == evidence.bbox), None)
            if source and source.conf < 75:
                d.issues.append("At least one summary amount is difficult to read. Check the extracted numbers.")
            if field in {"patient_paid", "insurance_paid", "responsibility"} and value < 0:
                d.issues.append(f"A negative {field.replace('_', ' ')} needs manual review.")
                continue
            setattr(d, field, value)
            d.evidence[field] = evidence
    if parsed.kind == "bill":
        # Require an explicit total to assess completeness; never infer it from rows.
        if d.total is None or d.balance is None:
            d.issues.append("The statement total or current balance was not read. Review the missing amount.")
    if parsed.kind == "eob":
        d.network = parsed.eob.network_status
        if re.search(r"\b(?:pending|in\s+process|not\s+yet\s+processed)\b", text, re.I):
            d.status = "pending"
        elif re.search(r"\b(?:claim\s+denied|denied\s+claim|claim\s+status\s*:\s*denied)\b", text, re.I):
            d.status = "denied"
        elif re.search(
            r"\b(?:claim\s+status\s*:\s*(?:paid|final|processed)|final\s+explanation|final\s+eob)\b", text, re.I
        ):
            d.status = "final"
        if not d.lines:
            # No itemised rows: read the summary box by column position (labels beside or above their amounts).
            box = eob_summary_box(visible.lines, Codes())
            for src, field in (("patient_resp_cents", "responsibility"), ("billed_cents", "total"), ("plan_paid_cents", "insurance_paid")):
                if getattr(d, field) is None and src in box:
                    cents, ln = box[src]
                    setattr(d, field, cents)
                    d.evidence[field] = ev(d.id, ln)
                    if ln.conf < 75:
                        d.issues.append("At least one summary amount is difficult to read. Check the extracted numbers.")
            if eob_summary_reconciles(box) is False:
                # Self-check: allowed amount should equal plan payment plus your share. Flag, never adjust.
                d.issues.append(
                    "The summary amounts we read from the insurance statement do not add up (allowed amount is not the plan's payment plus your share). "
                    "One may have been misread. Check the extracted numbers."
                )
        first_row = next((i for i, ln in enumerate(visible.lines) if find_dates(ln.text) and find_money(ln.text)), len(visible.lines))
        block = " ".join(ln.text for ln in visible.lines[max(0, first_row - 12) : first_row])
        if not any(sum(bool(p.search(ln.text)) for _, p in EOB_COLUMNS) >= 4 for ln in visible.lines) and sum(
            bool(p.search(block)) for _, p in EOB_COLUMNS
        ) < 4 and d.lines and not (
            d.lines
            and d.responsibility is not None
            and d.responsibility == sum(x.responsibility or 0 for x in d.lines)
            and d.total is not None
            and d.total == sum(x.charge for x in d.lines)
        ):
            d.issues.append("The insurance table headings are unclear. Review which amounts represent your share.")
        if d.lines and d.responsibility is not None and d.responsibility != sum(x.responsibility or 0 for x in d.lines):
            d.issues.append("The insurer’s printed total does not match the extracted patient shares.")
        if d.responsibility is None and d.lines:
            d.responsibility = sum(x.responsibility or 0 for x in d.lines)
        if d.total is None and d.lines:
            d.total = sum(x.charge for x in d.lines)
    if parsed.kind == "gfe":
        d.total = parsed.gfe.total_estimate_cents
    if not d.lines and parsed.kind == "eob" and d.total is not None and d.responsibility is not None:
        # Totals-only statement: usable once the user confirms the amounts; services are not compared line by line.
        d.issues.append("This statement lists totals only, so individual services were not compared. Confirm the amounts.")
    elif not d.lines and parsed.kind == "eob":
        # Never fail silently: say exactly which number is missing and how to supply it. The document is not
        # marked unusable, so entering the amount(s) under "Check the numbers we read" lets the review continue.
        missing = [label for value, label in ((d.total, "the total billed"), (d.responsibility, "your share (patient responsibility)")) if value is None]
        d.issues.append(
            f"{NEEDS_NUMBER} {' and '.join(missing)} on the insurance statement. "
            "Find it on your statement and type it in under “Check the numbers we read”, then re-check."
        )
    elif not d.lines:
        d.complete = False
        d.issues.append("No complete service rows were read.")
    for key, pattern in PII_PATTERNS.items():
        values = {m.group(1).strip().casefold() for ln in visible.lines for m in pattern.finditer(ln.text)}
        if key in {"PATIENT_NAME", "CLAIM_NUMBER"} and len(values) > 1:
            d.complete = False
            d.issues.append(
                "Multiple patients or claim identifiers appear in this document. Separate the claims before reviewing."
            )
    recognised = {(x.evidence.page, x.evidence.bbox) for x in d.lines if x.evidence}
    for ln in visible.lines:
        if (ln.page, ln.bbox) not in recognised and find_dates(ln.text) and find_money(ln.text):
            if not re.search(r"total|balance|statement|payment|account|claim|patient|issued|estimate", ln.text, re.I):
                d.complete = False
                d.issues.append("A dated amount could not be matched to a complete service row.")
    if any(w.detail.get("truncated") for w in parsed.warnings):
        d.complete = False
        d.issues.append("The service table exceeds the supported row limit.")
    d.issues = list(dict.fromkeys(d.issues))
    d.page_amounts = page_amounts(visible, d.id)
    return d
