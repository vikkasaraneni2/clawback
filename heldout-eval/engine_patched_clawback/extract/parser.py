"""Deterministic extractor: OCR lines -> typed Bill / EOB / GFE.

Rows are recognised by visible date, code and amount tokens. Explicit EOB
headings determine column meaning. Unreadable fields remain unresolved;
financial identities must not be used to rewrite source values.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from clawback.ingest import IngestedDoc, OcrLine
from clawback.models import (
    EOB,
    GFE,
    Bill,
    BillLine,
    DocKind,
    DocWarning,
    EOBLine,
    GFELine,
)
from typing import Protocol


class RefData(Protocol):
    def code_exists(self, code: str) -> bool: ...


from clawback.textutil import (
    KNOWN_MODIFIERS,
    code_candidates,
    find_code_tokens,
    find_dates,
    find_money,
)

_ZIP_RE = re.compile(r"\b[A-Z]{2}\s+(\d{5})(?:-\d{4})?\b")
_INT_TOKEN = re.compile(r"(?<![\w.,/$])(\d{1,3})(?![\w.,/])")

PII_PATTERNS = {
    "PATIENT_NAME": re.compile(
        r"\b(?:patient|member)(?:\s+name)?\s*[:\-]\s*([A-Za-z][A-Za-z .,'\-]{1,60}?)(?=\s{2,}|\s+(?:DOB|Date|Member|Account|Acct|Claim|Provider)\b|$)",
        re.I,
    ),
    "PATIENT_DOB": re.compile(r"\b(?:DOB|date\s+of\s+birth)\s*[:\-]?\s*([0-9/\-]{6,10})", re.I),
    "MEMBER_ID": re.compile(
        r"\b(?:member|subscriber|policy)\s*(?:id|#|no\.?|number)\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-]{3,20})", re.I
    ),
    "ACCOUNT_NUMBER": re.compile(
        r"\b(?:account|acct)\s*(?:#|no\.?|number)?\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-]{3,20})", re.I
    ),
    "CLAIM_NUMBER": re.compile(r"\bclaim\s*(?:#|no\.?|number|id)\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-]{3,20})", re.I),
}

_BILL_SUMMARY = [
    ("total_charges_cents", re.compile(r"total\s+charges?", re.I)),
    (
        "insurance_paid_cents",
        re.compile(r"insurance\s+(?:payments?|paid)|(?:plan|payer)\s+payments?|^\s*insurance\b(?!.*balance)", re.I),
    ),
    ("adjustments_cents", re.compile(r"adjustments?|contractual|discounts?", re.I)),
    ("patient_paid_cents", re.compile(r"patient\s+payments?|payments?\s+received|you\s+paid", re.I)),
    ("balance_due_cents", re.compile(r"balance\s+due|amount\s+due|please\s+pay|patient\s+balance|total\s+due", re.I)),
]

EOB_COLUMNS = [
    ("billed_cents", re.compile(r"billed|charged|charges?\b", re.I)),
    ("allowed_cents", re.compile(r"allowed|negotiated|approved", re.I)),
    # A discount column is billed minus allowed, not the allowed amount: it is converted below.
    ("discount_cents", re.compile(r"discount|savings", re.I)),
    ("plan_paid_cents", re.compile(r"plan\s+paid|paid\s+by\s+plan|we\s+paid|plan\s+pays|insurance\s+(?:paid|pays)|insurer\s+paid|payer\s+paid", re.I)),
    ("deductible_cents", re.compile(r"deductible", re.I)),
    ("copay_cents", re.compile(r"co-?pay", re.I)),
    ("coinsurance_cents", re.compile(r"co-?insurance", re.I)),
    ("not_covered_cents", re.compile(r"not\s+covered", re.I)),
    ("patient_resp_cents", re.compile(r"(?:you|patient|member)\s+owes?|may\s+owe|your\s+(?:share|responsibility)|(?:patient|member)\s+resp", re.I)),
]
DEFAULT_EOB_ORDER = [
    "billed_cents",
    "allowed_cents",
    "plan_paid_cents",
    "deductible_cents",
    "copay_cents",
    "coinsurance_cents",
    "patient_resp_cents",
]


@dataclass
class ParseResult:
    kind: DocKind
    bill: Bill | None = None
    eob: EOB | None = None
    gfe: GFE | None = None
    pii: dict[str, str] = field(default_factory=dict)
    provenance: dict[str, dict] = field(default_factory=dict)
    warnings: list[DocWarning] = field(default_factory=list)
    repairs: list[dict] = field(default_factory=list)


def classify(text: str, code_rows: int) -> DocKind:
    t = text.lower()
    if "explanation of benefits" in t or "this is not a bill" in t:
        return "eob"
    if "good faith estimate" in t:
        return "gfe"
    if code_rows > 0 or re.search(r"patient\s+bill|billing\s+statement|itemized\s+(?:bill|statement)|invoice", t):
        return "bill"
    return "unknown"


def extract_pii(lines: list[OcrLine]) -> dict[str, str]:
    pii: dict[str, str] = {}
    for ln in lines:
        for seg in re.split(r"\s{3,}", ln.text):
            for key, pat in PII_PATTERNS.items():
                if key in pii:
                    continue
                m = pat.search(seg)
                if m:
                    val = m.group(1).strip(" .,:-")
                    if len(val) >= 2:
                        pii[key] = val
    return pii


def _provider_block(lines: list[OcrLine]) -> tuple[str, list[str], str | None]:
    """Provider name, address lines and ZIP from the top-left of page 1."""
    top = [ln for ln in lines if ln.page == 0][:14]
    name, addr, zip5 = "", [], None
    for ln in top:
        seg = re.split(r"\s{3,}", ln.text.strip())[0].strip()
        if not seg:
            continue
        low = seg.lower()
        if not name:
            if re.search(r"statement|invoice|explanation|estimate|page \d", low) or find_dates(seg):
                continue
            words = re.findall(r"[A-Za-z]{3,}", seg)
            if len(words) < 2 or sum(ch.isalpha() for ch in seg) < 0.6 * len(seg.replace(" ", "")):
                continue  # OCR noise from logos or scan edges
            name = seg[:120]
            continue
        if re.search(r"patient|account|member|dob|claim", low):
            break
        if re.search(r"statement|invoice|estimate|page \d|date", low):
            continue
        m = _ZIP_RE.search(seg)
        addr.append(seg[:120])
        if m:
            zip5 = m.group(1)
            break
        if len(addr) >= 3:
            break
    return name, addr[:4], zip5


def _resolve_code(raw: str, ref: RefData) -> tuple[str | None, bool]:
    cands = code_candidates(raw)
    for c in cands:
        if ref.code_exists(c):
            return c, True
    if cands and cands[0] == raw.strip().upper():
        return cands[0], False
    return None, False


def _code_in_row(text: str, ref: RefData, taken: list[tuple[int, int]]):
    for start, end, raw, hy_mod in find_code_tokens(text):
        if any(s <= start < e or s < end <= e for s, e in taken):
            continue
        code, known = _resolve_code(raw, ref)
        if code:
            return start, end, code, known, hy_mod
    return None


# ---------------------------------------------------------------------------
# Layout-aware summary-box reader (Path A).
#
# Many EOBs print their headline totals not as "label: value" on one line, but as a box with
# the column labels on one line and the dollar amounts on the line below. The line-by-line and
# same-line readers cannot see that vertical relationship. This reader uses the horizontal
# position already encoded in each line (OCR / the PDF text layer emit wide column gaps as
# runs of spaces) to associate each label with the amount that sits under or beside it.
#
# It extracts no amount it cannot place in a column, and it never invents a value; a missing
# field stays missing, to be filled by the user. Callers may cross-check the result with
# arithmetic (allowed = plan paid + patient responsibility) before relying on it.
# ---------------------------------------------------------------------------
EOB_SUMMARY_LABELS = [
    ("patient_resp_cents", re.compile(
        r"(?:amount\s+)?you\s+(?:may\s+)?owe(?:\s+the)?(?:\s+provider)?|your\s+(?:responsibility|share|cost|portion)|"
        r"(?:patient|member)\s+(?:responsibilit|owes?|portion|cost|share)|what\s+you\s+owe|amount\s+you\s+owe|"
        r"your\s+out[\s-]?of[\s-]?pocket|patient\s+pays", re.I)),
    ("plan_paid_cents", re.compile(
        r"paid\s+by\s+(?:the\s+)?plan|plan\s+(?:paid|payment|pays)|amount\s+paid\s+by\s+plan|"
        r"benefit(?:\s+amount)?\s+paid|(?:we|insurer|insurance|payer)\s+paid|insurance\s+payment", re.I)),
    ("allowed_cents", re.compile(
        r"allowed(?:\s+amount)?|eligible(?:\s+amount)?|approved(?:\s+amount)?|(?:plan\s+|negotiated\s+)?allowance|"
        r"negotiated(?:\s+rate|\s+amount)?", re.I)),
    ("billed_cents", re.compile(
        r"(?:amount\s+)?billed|total\s+charges?|amount\s+charged|submitted(?:\s+charges?)?|charges?\b", re.I)),
    ("deductible_cents", re.compile(r"deductible", re.I)),
    ("copay_cents", re.compile(r"co-?pay(?:ment)?", re.I)),
    ("coinsurance_cents", re.compile(r"co-?insurance", re.I)),
]

_CELL = re.compile(r"\S(?:.*?\S)?(?=\s{2,}|$)")


def _cells(text: str) -> list[tuple[int, str]]:
    """Split a line into column cells at runs of two or more spaces, keeping each cell's offset."""
    return [(m.start(), m.group(0)) for m in _CELL.finditer(text)]


def _cell_label(cell: str) -> str | None:
    for field, pat in EOB_SUMMARY_LABELS:
        if pat.search(cell):
            return field
    return None


def eob_summary_box(lines, ref) -> dict[str, tuple[int, "OcrLine"]]:
    """Read EOB summary totals by column. Returns field -> (cents, source_line).

    Columns are matched by ORDER, never by character offset: the reader collapses every wide gap
    to three spaces, so offsets do not line up between a label row and the value row beneath it.
    When the columns cannot be counted off one-to-one, nothing is read from that row and the
    field is left for the user to supply. A field seen with two different amounts is dropped."""
    found: dict[str, tuple[int, OcrLine]] = {}
    conflict: set[str] = set()

    def record(field, cents, ln):
        if field is None or cents is None:
            return
        cents = abs(cents)
        if field in found and found[field][0] != cents:
            conflict.add(field)
        found.setdefault(field, (cents, ln))

    for i, ln in enumerate(lines):
        if _code_in_row(ln.text, ref, []) or find_dates(ln.text):
            continue
        cells = [c for _, c in _cells(ln.text)]
        labels = [_cell_label(c) for c in cells]
        if not any(labels):
            continue
        if find_money(ln.text):
            # Same line: "Label $x" in one cell, or a label cell followed by an amount-only cell.
            for k, (cell, field) in enumerate(zip(cells, labels)):
                if not field:
                    continue
                own = find_money(cell)
                if len(own) == 1:
                    record(field, own[0][2], ln)
                elif not own and k + 1 < len(cells) and not labels[k + 1]:
                    nxt = find_money(cells[k + 1])
                    if len(nxt) == 1:
                        record(field, nxt[0][2], ln)
            continue
        # Label row above a value row: headers on this line, the amounts on the next.
        single = len(cells) == 1  # one label alone on its line, its amount alone on the next
        for j in range(i + 1, min(i + 3, len(lines))):
            if _code_in_row(lines[j].text, ref, []) or find_dates(lines[j].text):
                break
            monies = [c for _, _, c in find_money(lines[j].text)]
            if not monies:
                if single:
                    break
                continue
            if single and (j != i + 1 or len(lines[j].text.strip()) > 16):
                break  # the next line is not just an amount; do not guess
            if len(monies) != len(cells):
                break  # columns cannot be counted off one-to-one (blank or merged cell); do not guess
            for field, cents in zip(labels, monies):
                record(field, cents, lines[j])
            break
    return {f: v for f, v in found.items() if f not in conflict}


def eob_summary_reconciles(box: dict[str, tuple[int, object]]) -> bool | None:
    """True/False if allowed = plan paid + patient responsibility can be checked, else None.

    Used only to flag a likely misread; never to change or invent a value."""
    try:
        a = box["allowed_cents"][0]
        p = box["plan_paid_cents"][0]
        r = box["patient_resp_cents"][0]
    except KeyError:
        return None
    return abs(a - (p + r)) <= 1


_STATE_ZIP = re.compile(r"[A-Za-z]{2,},\s+[A-Z]{2}\s+\d{5}(?:-\d{4})?\b")
MAX_LINES = 150


def _parse_row(text: str, ref: RefData) -> dict | None:
    if _STATE_ZIP.search(text):
        return None  # an address line: a ZIP such as 99213 must never be read as a procedure code
    dates = find_dates(text)
    monies = find_money(text)
    taken = [(s, e) for s, e, _ in dates] + [(s, e) for s, e, _ in monies]
    found = _code_in_row(text, ref, taken)
    if not found or not monies:
        return None
    c_start, c_end, code, known, hy_mod = found
    mods: list[str] = [hy_mod] if hy_mod else []
    cursor = c_end
    for m in re.finditer(r"\S+", text[c_end:]):
        tok = m.group(0).strip("-,;")
        if tok.upper() in KNOWN_MODIFIERS and len(mods) < 4 and not find_money(tok):
            mods.append(tok.upper())
            cursor = c_end + m.end()
        else:
            break
    # Modifiers printed in their own column (not next to the code): a column segment made
    # only of recognised modifier tokens, located before the amounts.
    if not mods:
        for seg in re.finditer(
            r"(?:(?<=\s{3})|^)([0-9A-Z]{2}(?:\s[0-9A-Z]{2}){0,2})(?=\s{3}|\s+\d{1,3}\s|$)", text[cursor : monies[0][0]]
        ):
            toks = seg.group(1).split()
            if toks and all(t in KNOWN_MODIFIERS for t in toks):
                mods = toks[:4]
                break
    first_money_start = monies[0][0]
    units = 1
    before = text[:first_money_start].rstrip()
    m_units = re.search(r"(?<![\w.,/$])(\d{1,4})[.,]?$", before)
    if m_units and m_units.start() >= cursor and not any(s <= m_units.start() < e for s, e, _ in dates):
        units = int(m_units.group(1))
    else:
        m_units = None
    desc = text
    for s, e in sorted(taken + [(c_start, cursor)], reverse=True):
        desc = desc[:s] + " " + desc[e:]
    if m_units:
        desc = re.sub(rf"\b{m_units.group(1)}[.,]?\s*$", "", desc.rstrip())
    desc = re.sub(r"\s+", " ", desc).strip(" |-:")[:80]
    return {
        "dos": dates[0][2] if dates else None,
        "code": code,
        "known": known,
        "mods": mods,
        "units": units,
        "monies": [c for _, _, c in monies],
        "desc": desc,
    }


def _summary_value(
    lines: list[OcrLine], pattern: re.Pattern, ref: RefData, confs: dict | None = None, field_name: str = ""
) -> int | None:
    value, conf = None, 100.0
    for ln in lines:
        found = None
        for seg in re.split(r"\s{3,}", ln.text):
            if pattern.search(seg) and not _code_in_row(seg, ref, []):
                monies = find_money(seg)
                if monies:
                    found = abs(monies[-1][2])
        # A label and its amount may be split into separate segments on one line.
        if found is None and pattern.search(ln.text) and not _code_in_row(ln.text, ref, []):
            monies = find_money(ln.text)
            if monies:
                found = abs(monies[-1][2])
        if found is not None:
            value, conf = found, ln.conf
    if confs is not None and field_name:
        confs[field_name] = conf
    return value


def parse_document(doc: IngestedDoc, ref: RefData) -> ParseResult:
    lines = doc.lines
    rows = []
    for ln in lines:
        row = _parse_row(ln.text, ref)
        if row:
            rows.append((ln, row))
    truncated = len(rows) > MAX_LINES
    rows = rows[:MAX_LINES]
    kind = classify(doc.text, len(rows))
    res = ParseResult(kind=kind, pii=extract_pii(lines))
    if truncated:
        res.warnings.append(
            DocWarning(
                code="low_ocr_confidence",
                doc_id=doc.doc_id,
                message=f"Only the first {MAX_LINES} lines were audited.",
                detail={"truncated": True},
            )
        )
    name, addr, zip5 = _provider_block(lines)
    if kind != "eob":  # an EOB's letterhead is the insurer, not the provider
        if name:
            res.pii["PROVIDER_NAME"] = name
        if addr:
            res.pii["PROVIDER_ADDRESS"] = "\n".join(addr)

    for ln, row in rows:
        if not row["known"]:
            res.warnings.append(
                DocWarning(
                    code="unknown_code",
                    doc_id=doc.doc_id,
                    message=f"Code {row['code']} is not in the reference data; checks for it are limited.",
                )
            )

    if kind == "bill":
        bill_lines, conf = [], {}
        for i, (ln, row) in enumerate(rows):
            if len(row["monies"]) > 2:
                continue  # an EOB-style row inside a bill is not a charge line
            lid = f"B{i + 1}"
            charge = row["monies"][-1]
            unit = row["monies"][-2] if len(row["monies"]) >= 2 else None
            bill_lines.append(
                BillLine(
                    line_id=lid,
                    dos=row["dos"],
                    code=row["code"],
                    modifiers=row["mods"],
                    units=row["units"],
                    unit_price_cents=unit,
                    charge_cents=charge,
                    description=row["desc"],
                    code_known=row["known"],
                )
            )
            conf[lid] = ln.conf
            res.provenance[lid] = {"page": ln.page, "bbox": ln.bbox}
        stmt = None
        for ln in lines[:25]:
            if re.search(r"statement\s+date|date\s+of\s+statement|bill\s+date|invoice\s+date|date\s+issued|issue\s+date|date\s+mailed|statement\s+issued", ln.text, re.I):
                d = find_dates(ln.text)
                if d:
                    stmt = d[0][2]
            if stmt:
                break
        parsed_ids = {id(ln) for ln, _ in rows}
        summary_re = re.compile("|".join(p.pattern for _, p in _BILL_SUMMARY) + r"|dob|birth|statement|issued", re.I)
        unreadable = sum(
            1
            for ln in lines
            if id(ln) not in parsed_ids
            and find_dates(ln.text)
            and find_money(ln.text)
            and not summary_re.search(ln.text)
        )
        bill = Bill(
            provider_name=name,
            provider_address=addr,
            provider_zip=zip5,
            statement_date=stmt,
            lines=bill_lines,
            unreadable_rows=unreadable,
        )
        if unreadable:
            res.warnings.append(
                DocWarning(
                    code="low_ocr_confidence",
                    doc_id=doc.doc_id,
                    message=f"{unreadable} line(s) on the bill could not be read reliably. Totals-based checks were "
                    "limited; please confirm the bill's lines.",
                    detail={"unreadable_rows": unreadable},
                )
            )
        field_conf: dict[str, float] = {}
        for fld, pat in _BILL_SUMMARY:
            setattr(bill, fld, _summary_value(lines, pat, ref, field_conf, fld))
        unreadable = [
            f.replace("_cents", "")
            for f, c in field_conf.items()
            if c < 70 and not any(r["field"] == f.replace("_cents", "") for r in res.repairs)
        ]
        missing = [
            f.replace("_cents", "") for f in ("total_charges_cents", "balance_due_cents") if getattr(bill, f) is None
        ]
        if unreadable or missing:
            res.warnings.append(
                DocWarning(
                    code="low_ocr_confidence",
                    doc_id=doc.doc_id,
                    message=(
                        "Some statement totals were hard to read ("
                        + ", ".join(sorted(set(unreadable + missing)))
                        + "). Checks that depend on them may be incomplete; please confirm them."
                    ),
                    detail={"fields": sorted(set(unreadable + missing))},
                )
            )
        res.bill = bill

    elif kind == "eob":
        # Column order comes from the header line whose column count best fits the rows
        # actually read; the default 7-column order is one candidate too.
        candidates = [DEFAULT_EOB_ORDER]
        for ln in lines:
            positions = []
            for key, pat in EOB_COLUMNS:
                m = pat.search(ln.text)
                if m:
                    positions.append((m.start(), key))
            if len(positions) >= 2:
                candidates.append([k for _, k in sorted(positions)])
        counts = [len(row["monies"]) for _, row in rows]
        best, best_fit = DEFAULT_EOB_ORDER, -1
        for cand in reversed(candidates[1:]):
            fit = sum(1 for c in counts if c == len(cand))
            if fit >= best_fit and fit > 0:
                best, best_fit = cand, fit
        if best_fit < 0 or sum(1 for c in counts if c == len(DEFAULT_EOB_ORDER)) > best_fit:
            best = DEFAULT_EOB_ORDER
        order = best
        if best_fit <= 0 and counts and all(c == 4 for c in counts):
            # Headings wrapped over several lines: accept billed, allowed, plan paid, you owe only when
            # every row satisfies allowed - plan paid = you owe, so the columns are confirmed by arithmetic.
            if all(row["monies"][1] - row["monies"][2] == row["monies"][3] and row["monies"][0] >= row["monies"][1] for _, row in rows):
                order = ["billed_cents", "allowed_cents", "plan_paid_cents", "patient_resp_cents"]
        eob_lines = []
        for i, (ln, row) in enumerate(rows):
            monies = row["monies"]
            if len(monies) != len(order):
                continue
            vals = dict(zip(order, monies))
            lid = f"E{i + 1}"
            eob_lines.append(
                EOBLine(
                    line_id=lid,
                    dos=row["dos"],
                    code=row["code"],
                    modifiers=row["mods"],
                    units=row["units"],
                    billed_cents=vals.get("billed_cents", 0),
                    allowed_cents=vals.get(
                        "allowed_cents",
                        vals.get("billed_cents", 0) - vals["discount_cents"] if "discount_cents" in vals else 0,
                    ),
                    plan_paid_cents=vals.get("plan_paid_cents", 0),
                    deductible_cents=vals.get("deductible_cents", 0),
                    copay_cents=vals.get("copay_cents", 0),
                    coinsurance_cents=vals.get("coinsurance_cents", 0),
                    not_covered_cents=vals.get("not_covered_cents", 0),
                    patient_resp_cents=vals.get("patient_resp_cents", 0),
                )
            )
            res.provenance[lid] = {"page": ln.page, "bbox": ln.bbox}
        low = doc.text.lower()
        network = (
            "out"
            if re.search(r"out[\s-]of[\s-]network", low)
            else "in"
            if re.search(r"in[\s-]network", low)
            else "unknown"
        )
        payer = ""
        for ln in lines[:6]:
            seg = re.split(r"\s{3,}", ln.text.strip())[0]
            if seg and "explanation" not in seg.lower() and not find_dates(seg):
                payer = seg[:120]
                break
        res.eob = EOB(
            payer_name=payer,
            network_status=network,
            lines=eob_lines,
            total_patient_resp_cents=sum(x.patient_resp_cents for x in eob_lines) if eob_lines else None,
            total_plan_paid_cents=sum(x.plan_paid_cents for x in eob_lines) if eob_lines else None,
        )

    elif kind == "gfe":
        gfe_lines = []
        for i, (ln, row) in enumerate(rows):
            lid = f"G{i + 1}"
            gfe_lines.append(GFELine(line_id=lid, code=row["code"], estimate_cents=abs(row["monies"][-1])))
            res.provenance[lid] = {"page": ln.page, "bbox": ln.bbox}
        issue = None
        for ln in lines:
            if re.search(r"date\s+(?:issued|of\s+estimate)|issue\s+date|estimate\s+date", ln.text, re.I):
                d = find_dates(ln.text)
                if d:
                    issue = d[0][2]
                    break
        total = _summary_value(lines, re.compile(r"total\s+estimated|estimated\s+total|total\s+expected", re.I), ref)
        res.gfe = GFE(
            provider_name=name,
            issue_date=issue,
            lines=gfe_lines,
            total_estimate_cents=total if total is not None else sum(g.estimate_cents for g in gfe_lines),
        )
    else:
        res.warnings.append(
            DocWarning(
                code="out_of_scope",
                doc_id=doc.doc_id,
                message=(
                    "No procedure codes were found. This may be a summary bill, a receipt, or a document "
                    "Clawback does not support. Ask the provider for an itemised bill with CPT/HCPCS codes."
                ),
            )
        )
    return res
