"""An evidence-first bill review. No model decides a finding or a dollar amount.

The headline is one whole-claim reconciliation difference, never a sum of
possibly overlapping flags. A missing prerequisite produces no headline.
"""

from __future__ import annotations
from collections import Counter, defaultdict
from datetime import date
from clawback import ledger
from clawback.domain import Answers, Check, Document, Evidence, Finding, Question, Reconciliation, Report
from clawback.identity import active_lines, link_documents, normal, same, same_key, provider_match
from clawback.reader import NEEDS_NUMBER
from clawback.textutil import fmt_money, REPEAT_MODIFIERS

SOURCES = [
    {
        "title": "CMS: Reading your Explanation of Benefits",
        "url": "https://www.cms.gov/files/document/11819-sample-explanation-benefits-508.pdf",
    },
]


def evidence(d, *fields):
    return [d.evidence[f] for f in fields if f in d.evidence]


EDITABLE = {
    "bill": [("total", "Total charges"), ("insurance_paid", "Insurance payments"), ("adjustments", "Adjustments"), ("patient_paid", "Payments you made"), ("balance", "Amount due")],
    "eob": [("total", "Total billed"), ("responsibility", "Your share (patient responsibility)")],
}
NON_NEGATIVE = {"insurance_paid", "patient_paid", "responsibility"}


def readings(d):
    """Each summary number as read, with the line it came from, so the user can check it."""
    out = []
    for field, label in EDITABLE.get(d.kind, []):
        e = d.evidence.get(field)
        out.append({
            "field": field,
            "label": label,
            "value": getattr(d, field),
            "evidence": e.model_dump() if e else None,
        })
    return out


def apply_corrections(documents, a):
    notes, unverified = [], []
    by_id = {d.id: d for d in documents}
    # One payment value: the answer to the payment question is written onto the bill first,
    # so the number editor shows it. An editor correction below then replaces it, and the
    # calculation reads only the bill's patient_paid field.
    if a.payments_confirmed and a.patient_paid is not None:
        for d in documents:
            if d.kind == "bill" and d.patient_paid != a.patient_paid:
                d.patient_paid = a.patient_paid
                d.evidence["patient_paid"] = Evidence(doc_id=d.id, page=0, bbox=(0, 0, 0, 0), text=f"Entered by you: {fmt_money(a.patient_paid)}", source="user")
    for key, value in a.corrections.items():
        doc_id, _, field = key.partition(":")
        d = by_id.get(doc_id)
        if not d or field not in dict(EDITABLE.get(d.kind, [])):
            continue
        if field in NON_NEGATIVE and value < 0:
            continue
        old = getattr(d, field)
        if old == value:
            continue
        setattr(d, field, value)
        label = dict(EDITABLE[d.kind])[field].lower()
        who = "bill" if d.kind == "bill" else "insurance statement"
        was = fmt_money(old) if old is not None else "nothing"
        # Check the typed number against the page: it must be printed somewhere on this document.
        hit = d.page_amounts.get(abs(value))
        if field == "patient_paid":
            # What you paid is your own record, not something the bill must print: no page check.
            d.evidence[field] = Evidence(doc_id=d.id, page=0, bbox=(0, 0, 0, 0), text=f"Entered by you: {fmt_money(value)}", source="user")
            notes.append(f"You corrected the {who}'s {label} from {was} to {fmt_money(value)}.")
        elif hit:
            d.evidence[field] = Evidence(
                doc_id=d.id, page=hit.page, bbox=hit.bbox, source="user",
                text=f"Entered by you: {fmt_money(value)}. Found on this line of the page: “{hit.text}”"[:700],
            )
            notes.append(f"You corrected the {who}'s {label} from {was} to {fmt_money(value)}. That amount is printed on the page.")
        else:
            d.evidence[field] = Evidence(doc_id=d.id, page=0, bbox=(0, 0, 0, 0), text=f"Entered by you: {fmt_money(value)}. Not found on the page.", source="user")
            unverified.append(f"{fmt_money(value)} as the {who}'s {label}")
            notes.append(f"You corrected the {who}'s {label} from {was} to {fmt_money(value)}. We could not find that amount on the page; you confirmed it.")
    return notes, unverified


def questions_for(kind, detail=None):
    data = {
        "same_claim": (
            "Do these documents concern the same patient, provider and claim?",
            "The services match, but an identifier is missing. A conflicting identifier cannot be overridden.",
            [("true", "Yes, I checked"), ("false", "No, these are different")],
        ),
        "final_eob": (
            "Has the insurer finished processing this claim?",
            "Use the latest final explanation of benefits. A pending or denied claim needs a different next step.",
            [("true", "Yes, this is final"), ("false", "No / I am not sure")],
        ),
        "network": (
            "Was this provider in network for this claim?",
            "Out-of-network responsibility can include amounts not shown in the usual cost-share total.",
            [("in", "In network"), ("out", "Out of network"), ("unknown", "I am not sure")],
        ),
        "amounts_reviewed": (
            "Have you checked the extracted dates and amounts?",
            "One or more readings were hard to read. Compare them with your original pages, then confirm or ask for a clearer copy.",
            [("true", "I checked the readings"), ("false", "I need a clearer copy")],
        ),
        "typed_confirmed": (
            "Is the number you typed exactly what is printed?",
            "We could not find a number you typed anywhere on that document. Check it for a typo against the page. To change it, edit it under “Check the numbers we read”.",
            [("true", "Yes, it is printed exactly like that"), ("false", "No, let me fix it")],
        ),
        "patient_paid": (
            "How much have you already paid toward this bill?",
            "The insurer’s statement may not subtract payments you made directly to the provider. Enter 0.00 if none.",
            [],
        ),
    }
    title, default, choices = data[kind]
    detail = detail or default
    return Question(key=kind, title=title, detail=detail, choices=[{"value": v, "label": l} for v, l in choices])


def audit(documents: list[Document], answers: Answers | None = None, as_of: date | None = None) -> Report:
    a, today = answers or Answers(), as_of or date.today()
    # Work on copies so a correction can be undone by simply not sending it again.
    documents = [d.model_copy(deep=True) for d in documents]
    corrected, unverified = apply_corrections(documents, a)
    for d in documents:
        if d.kind == "eob" and not d.lines and d.total is not None and d.responsibility is not None and any(i.startswith(NEEDS_NUMBER) for i in d.issues):
            # The user supplied the numbers we could not find: replace the prompt with the totals-only note.
            d.issues = [i for i in d.issues if not i.startswith(NEEDS_NUMBER)] + [
                "This statement lists totals only, so individual services were not compared. Confirm the amounts."
            ]
    r = Report(
        status="incomplete",
        title="A little more information is needed",
        summary="Add an itemized bill to begin.",
        created_on=today,
        reference_sources=SOURCES,
        limitations=[
            "This review compares the supplied documents. It does not establish legal liability, medical necessity, or money recovered.",
            "Medicare coding edits and price benchmarks are not used to calculate the headline amount.",
        ],
    )
    r.documents = [
        {
            "id": d.id,
            "filename": d.filename,
            "kind": d.kind,
            "lines": len(d.lines),
            "issues": d.issues,
            "complete": d.complete,
            "reviewed": d.reviewed,
            "readings": readings(d),
        }
        for d in documents
    ]
    bills, eobs = ([d for d in documents if d.kind == k] for k in ("bill", "eob"))
    sig = lambda d: (d.balance, d.total, tuple((x.date, x.code, x.charge) for x in d.lines))
    if len(documents) == 2 and len(bills) == 2 and sig(bills[0]) == sig(bills[1]):
        r.status, r.title = "blocked", "You uploaded the same document twice"
        r.summary = "Add the insurance statement (explanation of benefits) in the second slot."
        r.next_action = "Choose the insurance statement for the second document."
        return finish(r, bills[0])
    if not bills and any(d.kind not in ("bill", "eob", "gfe") for d in documents):
        r.status, r.title = "incomplete", "We couldn't read the medical bill clearly"
        r.summary = "We couldn't read the medical bill clearly. Upload a sharper, upright copy."
        r.next_action = "Upload a sharper, upright copy of the bill (a PDF saved from your provider's portal reads best)."
        return finish(r, None)
    if len(bills) != 1:
        r.status = "blocked" if len(bills) > 1 else "incomplete"
        r.title = "Review one bill at a time" if bills else "An itemized bill is needed"
        r.summary = (
            "Keep one current provider bill and its matching insurance statements."
            if bills
            else "A summary, estimate or insurance statement alone cannot establish what the provider is asking you to pay."
        )
        r.next_action = (
            "Request an itemized bill with service dates, charges, adjustments, payments and the current balance."
        )
        return finish(r, bills[0] if bills else None)
    bill = bills[0]
    if any(d.currency != "USD" for d in documents):
        r.status, r.title = "blocked", "These documents need a currency review"
        r.summary = "The supported comparisons use US dollars. Amounts in different currencies cannot be subtracted."
        r.next_action = "Use statements in the same supported currency."
        return finish(r, bill)
    digests = [d.sha256 for d in documents if d.sha256]
    if len(digests) != len(set(digests)):
        r.status, r.title = "blocked", "The same document was uploaded twice"
        r.summary = "Remove the duplicate. Repeated uploads must not be counted as extra services or payments."
        return finish(r, bill)
    arithmetic_checks(bill, r)
    duplicate_checks(bill, r)
    date_checks(documents, today, r)
    # A statement with no service rows is still usable when its total billed and patient share are known,
    # whether we read them from its summary box or the user typed them in.
    unread = [d for d in [bill, *eobs] if not d.lines and not (d.kind == "eob" and d.total is not None and d.responsibility is not None)]
    if eobs and unread:
        # Our reading failed. Say so; never present it as a mismatch or ask for documents the user already gave us.
        who = " and the ".join("insurance statement" if d.kind == "eob" else "bill" for d in unread)
        r.status, r.title = "incomplete", f"We couldn't read the service rows on the {who}"
        need = [
            label
            for d in unread
            if d.kind == "eob"
            for value, label in ((d.total, "the total billed"), (d.responsibility, "your share (patient responsibility)"))
            if value is None
        ]
        if need and all(d.kind == "eob" for d in unread):
            # Guided fallback: name the missing number(s) and ask the user to point us to them.
            which = " and ".join(dict.fromkeys(need))
            r.title = "We need you to point us to a number on the insurance statement"
            r.summary = (
                f"This is a reading problem on our side, not a sign that your documents don't match. We could not find {which}. "
                "Find it on your statement and type it in under “Check the numbers we read” below, then press “Re-check with my corrections”."
            )
            r.next_action = f"Type in {which} from your insurance statement below, then re-check."
        else:
            r.summary = (
                f"This is a reading problem on our side, not a sign that your documents don't match. "
                "Check the numbers we did read below, or try a PDF downloaded from the provider's or insurer's website."
            )
            r.next_action = "Check the numbers below, or upload a PDF downloaded from the website instead of a scan."
        r.checks.append(Check(key="linkage", label="Match the documents", status="blocked", detail=f"Could not check: no service rows were read on the {who}."))
        return finish(r, bill)
    link = link_documents(bill, eobs, a)
    variances = ledger.compare(bill, eobs) if link.status == "matched" else []
    if link.status == "matched":
        r.findings.extend(ledger.findings(variances, bill))
        r.checks.append(
            Check(
                key="ledger",
                label="Compare the bill's entries with the statement",
                status="needs_review" if variances else "passed",
                detail=" ".join(ledger.explain(v) for v in variances) + ledger.net_note(variances)
                if variances
                else "Charges, insurance payment and discount on the bill agree with the statement wherever both show them.",
            )
        )
    r.checks.append(
        Check(
            key="linkage",
            label="Match the documents",
            status="passed"
            if link.status == "matched"
            else "needs_review"
            if link.status == "confirmation"
            else "blocked",
            detail=link.reason,
        )
    )
    if link.unmatched_bill or link.unmatched_insurance:

        def describe(lines):
            return (
                "; ".join(
                    f"{x.date}: {x.code or x.description}, quantity {x.units}, {fmt_money(x.charge)}" for x in lines[:3]
                )
                or "none"
            )

        r.findings.append(
            Finding(
                id="claim-rows",
                kind="claim_mismatch",
                level="review",
                title="Some service rows do not line up",
                explanation="Unmatched bill readings: "
                + describe(link.unmatched_bill)
                + ". Unmatched insurance readings: "
                + describe(link.unmatched_insurance)
                + ".",
                evidence=[x.evidence for x in link.unmatched_bill + link.unmatched_insurance if x.evidence],
                action="Compare the highlighted rows. A code, date or amount may have been misread, or the documents may concern different services. Use a clearer copy if needed.",
            )
        )
    if link.status != "matched":
        r.status = (
            "needs_review" if link.status == "confirmation" else "incomplete" if link.status == "missing" else "blocked"
        )
        r.title = (
            "Confirm the claim before comparing balances"
            if link.status == "confirmation"
            else "The documents cannot yet be compared"
        )
        r.summary = link.reason
        key_ = lambda x: x.code or normal(x.description)
        bc_, ec_ = {key_(x) for x in bill.lines if key_(x)}, {key_(x) for e in eobs for x in e.lines if key_(x)}
        if link.status == "blocked" and bc_ < ec_:
            # Every service we read on the bill is on the statement, but the statement has more:
            # most likely we could not read all of the bill, not that it is a different visit.
            r.title = "We couldn't read the medical bill clearly"
            r.summary = "We couldn't read the medical bill clearly. Upload a sharper, upright copy."
            r.next_action = "Upload a sharper, upright copy of the bill."
            return finish(r, bill)
        differ = [e for e in eobs if not e.lines and e.total is not None and e.responsibility is not None and e.total != bill.total]
        if link.status == "blocked" and bill.lines and differ:
            # Totals-only statement whose billed total is not the bill's: say so with both numbers.
            r.title = "The bill and the insurance statement show different totals"
            r.summary = (
                f"The bill's total charges are {fmt_money(bill.total) if bill.total is not None else 'not shown'}, but the insurance statement's total billed is {fmt_money(differ[0].total)}. "
                "The statement lists totals only, so we need these to agree before comparing what you owe. "
                "Check both numbers under “Check the numbers we read”; if they are right, the statement may be for a different claim or only part of this bill."
            )
            r.next_action = "Check the two totals below. If they are right, ask your insurer for the statement that covers this whole bill."
            return finish(r, bill)
        if link.status == "blocked" and bc_ and not ec_:
            # The statement has no service rows we could read: a reading problem, not a mismatch.
            r.title = "We couldn't read the insurance statement's service lines"
            r.summary = (
                "We couldn't read the service lines on the insurance statement, so we could not compare it with the bill. "
                "Its column headings may use wording we do not recognise. This does not mean the documents are for different visits."
            )
            r.next_action = "Check that the statement lists each service with its charge, or upload a clearer copy."
            return finish(r, bill)
        if link.status == "blocked":
            diffs = line_differences(bill, eobs)
            same_party = not any(
                not (attr == "provider" and provider_match(bill.identity.provider, e.identity.provider))
                and same_key(attr, getattr(bill.identity, attr))
                and same_key(attr, getattr(e.identity, attr))
                and same_key(attr, getattr(bill.identity, attr)) != same_key(attr, getattr(e.identity, attr))
                for attr in ("patient", "provider", "claim", "member")
                for e in eobs
            ) and any(
                same_key("patient", bill.identity.patient) and same_key("patient", bill.identity.patient) == same_key("patient", e.identity.patient)
                for e in eobs
            )
            if diffs and same_party:
                only_repeats = len(diffs) == len(repeated_rows(bill, eobs)[0])
                r.title = (
                    "The bill lists a service more times than the insurance statement"
                    if only_repeats
                    else "The bill and the insurance statement disagree on specific lines"
                )
                r.summary = (
                    "The patient and provider match, but these lines differ between the two documents: "
                    + "; ".join(diffs[:6])
                    + ". No balance difference is stated until these are explained."
                )
                r.limitations = [link.reason] + diffs + r.limitations
                r.next_action = "Ask billing to explain these differences or send a corrected bill."
                return finish(r, bill)
        if link.status != "confirmation":
            found = mismatch_details(bill, eobs)
            if found:
                r.summary = "These may not be the same visit. As read from your PDFs: " + "; ".join(found) + "."
                r.limitations = [link.reason] + found + r.limitations
        if link.status == "confirmation":
            r.questions.append(questions_for("same_claim"))
        r.next_action = (
            "Confirm the missing claim details."
            if link.status == "confirmation"
            else "Request the matching, complete insurance statement and current itemized bill."
        )
        return finish(r, bill)
    blockers = []
    assumptions = []
    if bill.date is None or any(e.date is None for e in eobs):
        # Not a blocker: identity, status and scope are checked separately. The gap is stated, not hidden.
        assumptions.append(
            "No statement date was found on at least one document, so we could not check that the bill is newer than the insurance statement."
        )
    if any(d.date and d.date > today for d in [bill, *eobs]):
        blockers.append("A statement is dated in the future. Confirm the document date before comparing balances.")
    if link.user_confirmed:
        assumptions.append("You confirmed the documents concern the same patient, provider and claim.")
    assumptions.extend(corrected)
    if any(not d.complete for d in [bill, *eobs]):
        blockers.append("At least one document is incomplete or has unreadable service rows.")
    if any(d.lines and any(x.date and x.date > today for x in d.lines) for d in [bill, *eobs]):
        blockers.append("A service is dated in the future. Confirm the service dates.")
    if bill.date and any(x.date and x.date > bill.date for x in bill.lines):
        blockers.append("A service is dated after the bill. Confirm the statement and service dates.")
    if bill.total is None or bill.balance is None:
        blockers.append("The bill’s total charges and current balance are required.")
    elif sum(x.charge for x in bill.lines) != bill.total:
        blockers.append(
            "The bill’s service rows do not add up to its stated charges. Resolve that difference before comparing entire claims."
        )
    if bill.prior_balance:
        blockers.append("The bill includes a previous balance. A claim-level bill or full account ledger is needed.")
    hard = [i for d in [bill, *eobs] for i in d.issues if "shows two different" in i or "Upload every page" in i]
    if hard:
        # Two printed values, or a missing page: no amount, and no "I checked it" shortcut.
        blockers.extend(dict.fromkeys(hard))
        hard_msg = " ".join(dict.fromkeys(hard))
    elif any(d.issues and not d.reviewed for d in [bill, *eobs]) and not a.amounts_reviewed:
        r.questions.append(questions_for("amounts_reviewed", readings_to_check([bill, *eobs])))
        blockers.append("Some extracted readings or document versions need your confirmation.")
    elif any(d.issues for d in [bill, *eobs]):
        assumptions.append("You reviewed the extracted readings and document versions.")
    if unverified and not a.typed_confirmed:
        # A typed-in number that is not printed on the page is not used until the user re-confirms it.
        q = questions_for("typed_confirmed")
        q.detail = f"You typed {'; '.join(unverified)}. " + q.detail
        r.questions.append(q)
        blockers.append(f"A number you typed was not found on the page ({'; '.join(unverified)}). Check it for a typo, or confirm it is printed exactly like that.")
    over = [e for e in eobs if e.total is not None and e.responsibility is not None and e.total >= 0 and e.responsibility > e.total]
    if over:
        # Always wrong, however it was obtained: a patient share cannot exceed the amount billed.
        blockers.append(
            f"The insurance statement's patient share ({fmt_money(over[0].responsibility)}) is larger than its total billed ({fmt_money(over[0].total)}), which cannot be right. "
            "Check both numbers under “Check the numbers we read”."
        )
    if any(e.status == "denied" for e in eobs):
        blockers.append(
            "The insurance statement shows this claim as denied, so the ordinary comparison cannot establish what you owe. Ask your insurer why it was denied and what you can do next; ask the provider whether it is billing you while that is open."
        )
    elif any(e.status in {"pending", "denied"} for e in eobs) or a.final_eob is False:
        blockers.append(
            "The insurer has not confirmed a final paid claim. Ask the insurer about the claim status first."
        )
    elif any(e.status == "unknown" for e in eobs):
        if a.final_eob is not True:
            r.questions.append(questions_for("final_eob"))
            blockers.append("Final claim processing has not been established.")
        else:
            assumptions.append("You confirmed that the insurance statements are final.")
    if bill.date and any(e.date and e.date > bill.date for e in eobs):
        blockers.append(
            "The bill predates the insurance statement. Ask for an updated bill before treating the difference as an error."
        )
    networks = {e.network for e in eobs}
    network = (
        a.network
        if a.network != "unknown" and "out" not in networks
        else ("out" if "out" in networks else "in" if networks == {"in"} else "unknown")
    )
    if network == "out":
        blockers.append(
            "This is an out-of-network claim. The ordinary in-network balance comparison does not establish patient responsibility."
        )
    elif network == "unknown":
        assumptions.append(
            "The statement does not say whether the provider is in network. This comparison treats the insurer’s patient responsibility as the amount you owe; if the provider is out of network, ask your insurer."
        )
    elif networks != {"in"}:
        assumptions.append("You confirmed that the provider was in network for this claim.")
    if any(e.responsibility is None or any(x.responsibility is None for x in e.lines) for e in eobs):
        blockers.append("The insurer’s patient-responsibility amounts are missing.")
    if any(e.lines and e.responsibility != sum(x.responsibility or 0 for x in e.lines) for e in eobs):
        blockers.append("An insurance statement’s patient-responsibility total disagrees with its rows.")
    if any(e.lines and e.total is not None and e.total != sum(x.charge for x in e.lines) for e in eobs):
        blockers.append("An insurance statement’s billed total disagrees with its rows.")
    paid = bill.patient_paid
    paid_by_user = getattr(bill.evidence.get("patient_paid"), "source", "") == "user"
    if paid is None:
        r.questions.append(questions_for("patient_paid"))
        blockers.append("Payments already made to the provider need confirmation.")
    elif paid_by_user and paid > sum(e.responsibility or 0 for e in eobs):
        blockers.append(
            f"The payments counted ({fmt_money(paid)}) are more than the insurer's patient responsibility "
            f"({fmt_money(sum(e.responsibility or 0 for e in eobs))}). Check the payment amount; if it is right, "
            "ask billing about a refund or credit instead of a balance difference."
        )
    elif paid_by_user:
        assumptions.append("You supplied the amount already paid toward this bill.")
    r.checks.append(
        Check(
            key="coverage",
            label="Check ordinary explanations",
            status="blocked" if blockers else "passed",
            detail=" ".join(dict.fromkeys(blockers))
            if blockers
            else "The claim is complete, final, in network, and aligned with the bill. Payments are accounted for.",
        )
    )
    if blockers:
        r.status, r.title = "needs_review", "Resolve these details before comparing balances"
        r.summary = blockers[0]
        if hard:
            r.title = "A page is missing" if "Upload every page" in hard_msg else "A document shows two different amounts"
            r.summary = hard_msg
        r.next_action = (
            "Add the missing page(s) and start a new review."
            if hard and "Upload every page" in hard_msg
            else "Ask the provider or insurer which amount is current, then start a new review."
            if hard
            else "Answer the questions below."
            if r.questions
            else "Request an updated, clearer or corrected statement from the provider or insurer."
        )
        r.limitations = list(dict.fromkeys(blockers)) + r.limitations
        return finish(r, bill)
    if bill.balance < 0:
        # Runs only after every validation check above has passed. A credit printed on a
        # statement is not proof of a refund: it may be applied to another visit or account.
        credit = fmt_money(-bill.balance)
        r.status = "ready"
        r.title = f"The bill shows a {credit} credit"
        r.summary = (
            f"The bill's balance is negative ({credit}), so the account appears to have a credit. "
            "A credit on a statement does not by itself confirm a refund is owed; it may be applied to another bill. "
            "Ask billing to confirm the credit and whether it will be refunded."
        )
        r.next_action = "Ask billing to confirm the credit in writing and tell you whether it will be refunded or applied elsewhere."
        r.checks.append(
            Check(
                key="balance",
                label="Reconcile the balance",
                status="needs_review",
                detail=f"The bill shows a balance of {fmt_money(bill.balance)}. No difference was calculated; the credit needs confirmation from billing.",
            )
        )
        r.letter = ""
        return finish(r, bill)
    pr = sum(e.responsibility for e in eobs)
    remaining = max(pr - paid, 0)
    difference = max(bill.balance - remaining, 0)
    r.reconciliation = Reconciliation(
        bill_balance=bill.balance,
        eob_responsibility=pr,
        patient_paid=paid,
        remaining=remaining,
        difference=difference,
        document_ids=[bill.id, *[e.id for e in eobs]],
        assumptions=assumptions,
    )
    r.amount = difference
    r.checks.append(
        Check(
            key="balance",
            label="Reconcile the balance",
            status="passed",
            detail=f"{fmt_money(pr)} patient responsibility minus {fmt_money(paid)} already paid leaves {fmt_money(remaining)}. The bill requests {fmt_money(bill.balance)}.",
        )
    )
    r.status = "ready"
    if difference:
        r.title = f"{fmt_money(difference)} needs an explanation"
        r.summary = "The current bill is higher than the remaining patient share on the matching insurance statement. Ask billing to explain the difference or send a corrected bill."
        r.findings.insert(
            0,
            Finding(
                id="balance-difference",
                kind="balance_difference",
                level="discrepancy",
                title="The bill is higher than the remaining patient share",
                amount=difference,
                explanation=r.checks[-1].detail,
                evidence=evidence(bill, "balance", "patient_paid")
                + [
                    ev
                    for e in eobs
                    for ev in (evidence(e, "responsibility") or [x.evidence for x in e.lines if x.evidence])
                ],
                action="Request an account reconciliation and a corrected statement if no other amount is due.",
                rule="Whole-claim document reconciliation",
                assumptions=assumptions,
            ),
        )
        r.next_action = "Review the evidence, then prepare the billing inquiry."
        if variances:
            r.summary += " Separately, " + "; ".join(ledger.headline(v) for v in variances) + "." + ledger.net_note(variances)
        return finish(r, bill)
    short = ledger.underbilled(bill.balance, remaining, evidence(bill, "balance"))
    if short:
        r.findings.append(short)
    clauses = [ledger.headline(v) for v in variances]
    if short:
        clauses.insert(0, f"the bill asks for {fmt_money(short.amount)} less than you owe")
    # The page shows this title as the heading when there is no excess, so a clean result keeps its short form.
    base = "Balances match" if bill.balance == remaining else "No excess balance"
    r.title = f"{base}, but {join_clauses(clauses)}" if clauses else base + "."
    r.summary = "This comparison found no excess balance. It does not establish that every billed service or coverage decision is correct."
    if short:
        r.summary = short.explanation + " " + r.summary
    if variances:
        r.summary += " " + " ".join(ledger.explain(v) for v in variances) + ledger.net_note(variances)
    r.next_action = (
        "Ask billing to correct the entries below and send an updated ledger."
        if variances
        else "Keep the documents. Review any separate questions listed below."
    )
    return finish(r, bill)


def join_clauses(clauses):
    return clauses[0] if len(clauses) == 1 else ", ".join(clauses[:-1]) + " and " + clauses[-1]


def readings_to_check(documents):
    """The specific readings behind the confirmation question, so the user knows what to compare."""
    names = {"bill": "Bill", "eob": "Insurance statement"}
    items = [f"{names.get(d.kind, 'Document')}: {issue}" for d in documents if not d.reviewed for issue in d.issues]
    return " ".join(list(dict.fromkeys(items))[:3]) or None


def arithmetic_checks(bill, r):
    issues = 0
    for line in bill.lines:
        if line.unit_price is not None and line.units * line.unit_price != line.charge:
            issues += 1
            r.findings.append(
                Finding(
                    id="arithmetic-" + line.id,
                    kind="line_arithmetic",
                    level="review",
                    title="A line’s quantity and price do not match its charge",
                    amount=abs(line.charge - line.units * line.unit_price),
                    explanation=f"{line.units} × {fmt_money(line.unit_price)} = {fmt_money(line.units * line.unit_price)}, while the line shows {fmt_money(line.charge)}. Confirm the column meanings and the reading.",
                    evidence=[line.evidence] if line.evidence else [],
                    action="Ask billing to confirm the quantity, unit price and charge.",
                )
            )
    if bill.total is not None and bill.complete and sum(x.charge for x in bill.lines) != bill.total:
        issues += 1
        r.findings.append(
            Finding(
                id="total-arithmetic",
                kind="total_arithmetic",
                level="review",
                title="The line items and total differ",
                amount=abs(bill.total - sum(x.charge for x in bill.lines)),
                explanation=f"The extracted lines sum to {fmt_money(sum(x.charge for x in bill.lines))}; stated charges are {fmt_money(bill.total)}. A missing row or previous balance could explain the difference.",
                evidence=evidence(bill, "total"),
                action="Check the extracted rows and request the full account ledger if needed.",
            )
        )
    parts = [bill.total, bill.insurance_paid, bill.adjustments, bill.patient_paid, bill.balance]
    if all(p is not None for p in parts) and not bill.prior_balance:
        expected = bill.total - bill.insurance_paid - bill.adjustments - bill.patient_paid
        if expected != bill.balance:
            issues += 1
            r.findings.append(
                Finding(
                    id="balance-arithmetic",
                    kind="balance_arithmetic",
                    level="review",
                    title="The bill’s own balance calculation differs",
                    amount=abs(bill.balance - expected),
                    explanation=f"Charges less listed insurance payments, adjustments and patient payments equal {fmt_money(expected)}; the balance shown is {fmt_money(bill.balance)}.",
                    evidence=evidence(bill, "total", "insurance_paid", "adjustments", "patient_paid", "balance"),
                    action="Ask for a ledger showing how the current balance was calculated.",
                )
            )
    ran = (
        any(line.unit_price is not None for line in bill.lines)
        or (bill.total is not None and bill.complete)
        or (all(p is not None for p in parts) and not bill.prior_balance)
    )
    r.checks.append(
        Check(
            key="arithmetic",
            label="Check the arithmetic",
            status="needs_review" if issues else "passed" if ran else "not_applicable",
            detail=" ".join(f"{f.title}: {f.explanation}" for f in r.findings if f.kind in {"line_arithmetic", "total_arithmetic", "balance_arithmetic"})
            if issues
            else "No arithmetic discrepancy was found in the quantities and totals available." if ran else "Could not check: the bill\u2019s totals, payments or unit prices were not found, so its arithmetic was not tested.",
        )
    )


def duplicate_checks(bill, r):
    groups = defaultdict(list)
    credits = defaultdict(int)
    for line in bill.lines:
        key = (
            line.date,
            line.code or normal(line.description),
            tuple(sorted(line.modifiers)),
            line.units,
            abs(line.charge),
        )
        if line.charge < 0:
            credits[key] += 1
        else:
            groups[key].append(line)
    count = 0
    for key, lines in groups.items():
        if len(lines) - credits[key] <= 1 or set(lines[0].modifiers) & REPEAT_MODIFIERS:
            continue
        count += 1
        r.findings.append(
            Finding(
                id="repeat-" + lines[0].id,
                kind="repeat_service",
                level="review",
                title="Possible duplicate charge: a service appears more than once",
                explanation=f"{len(lines)} entries for {lines[0].code or lines[0].description or 'the same service'} on {lines[0].date.isoformat() if lines[0].date else 'the same date'}, each {fmt_money(lines[0].charge)} ({fmt_money(sum(x.charge for x in lines))} in total). This can be a legitimate repeat; the documents alone do not establish duplicate billing.",
                evidence=[x.evidence for x in lines if x.evidence],
                action="Ask whether these entries represent separate services. No duplicate-charge savings have been assumed.",
            )
        )
    r.checks.append(
        Check(
            key="repeats",
            label="Check repeated charges and credits",
            status="needs_review" if count else "passed",
            detail=" ".join(f"{f.explanation}" for f in r.findings if f.kind == "repeat_service")
            if count
            else "No unexplained identical repeats were found; reversal lines and repeat modifiers were considered.",
        )
    )


def date_checks(documents, today, r):
    issues = []
    for d in documents:
        if d.date and d.date > today:
            issues.append(d)
            r.findings.append(
                Finding(
                    id="statement-date-" + d.id,
                    kind="statement_date",
                    level="review",
                    title="A statement date needs checking",
                    explanation=f"The statement is dated {d.date.isoformat()}, after today.",
                    evidence=evidence(d, "date"),
                    action="Confirm the statement date against the original document.",
                )
            )
        for line in d.lines:
            if line.date and (line.date > today or (d.kind == "bill" and d.date and line.date > d.date)):
                issues.append(line)
                r.findings.append(
                    Finding(
                        id="date-" + line.id,
                        kind="service_date",
                        level="review",
                        title="A service date needs checking",
                        explanation=f"The service is dated {line.date.isoformat()}, after today or after the bill’s statement date.",
                        evidence=[line.evidence] if line.evidence else [],
                        action="Confirm the date against the original document.",
                    )
                )
    r.checks.append(
        Check(
            key="dates",
            label="Check dates",
            status="needs_review" if issues else "passed",
            detail="Review the flagged service dates."
            if issues
            else "No future statement, future service or service after the bill date was found.",
        )
    )


def finish(r: Report, bill: Document | None):
    provider = bill.identity.provider if bill and bill.identity.provider else "the billing office"
    r.recipient = provider
    start = "Hello,\n\nI am requesting a review of my account."
    if r.reconciliation and r.amount:
        c = r.reconciliation
        body = (
            f" My current statement asks for {fmt_money(c.bill_balance)}. The matching insurance statement lists "
            f"{fmt_money(c.eob_responsibility)} as my patient responsibility. After {fmt_money(c.patient_paid)} in payments "
            f"already made, the remaining share is {fmt_money(c.remaining)}. The difference is {fmt_money(c.difference)}.\n\n"
            "Please provide an account ledger explaining this difference, or a corrected statement if the balance is incorrect."
        )
    elif r.status in {"blocked", "incomplete", "needs_review"}:
        # No amount can be calculated: draft a request for exactly what is missing, and state no amount.
        r.letter, recipient = missing_info_letter(r, provider)
        if recipient:
            r.recipient = recipient
        return r
    elif any(f.level == "review" for f in r.findings):
        body = "\n\nPlease explain the service entries identified below and provide the corresponding account ledger."
    else:
        r.letter = ""
        return r
    points = [f"{f.title}: {f.explanation} {f.action}" for f in r.findings if f.level == "review"][:6]
    if points:
        body += "\n\nQuestions:\n" + "\n".join("- " + p for p in points)
    r.letter = start + body + "\n\nThank you,\n[Your name]\n[Account or claim number]"
    return r


# What to request when a review cannot reach an amount. Each entry is (text the review already shows,
# who holds the missing document, what to ask for). Questions the user can answer themselves
# (network, same claim, payments made) and upload mistakes get no letter.
MISSING_INFO = [
    ("An itemized bill is needed", "provider", "An itemized bill for this visit, showing each service date, procedure code, charge, adjustment, payment and the current balance."),
    ("We couldn't read the medical bill clearly", "provider", "A clear, complete copy of the itemized bill for this visit (a PDF from the patient portal is ideal)."),
    ("The bill says it has", "provider", "A complete copy of my bill, including every page."),
    ("Your bill shows two different", "provider", "Confirmation of which amount on my bill is current, or a corrected statement."),
    ("The bill includes a previous balance", "provider", "A claim-level itemized bill or account ledger for this visit, separate from any earlier balance."),
    ("service rows do not add up to its stated charges", "provider", "A corrected itemized bill whose service lines add up to the total charges."),
    ("The bill predates the insurance statement", "provider", "An updated bill that reflects my insurer's final decision on this claim."),
    ("The documents cannot yet be compared", "insurer", "The explanation of benefits for this exact visit: the same patient, provider, service dates and claim."),
    ("has not confirmed a final paid claim", "insurer", "Confirmation of this claim's current status, and the final explanation of benefits once it is processed."),
    ("Final claim processing has not been established", "insurer", "Confirmation that this claim has been finally processed, and the final explanation of benefits."),
    ("The insurance statement says it has", "insurer", "A complete copy of the explanation of benefits, including every page."),
    ("Your insurance statement shows two different", "insurer", "Confirmation of which amount on the explanation of benefits is current."),
    ("patient-responsibility", "insurer", "A complete explanation of benefits showing my patient responsibility for each service."),
    ("billed total disagrees with its rows", "insurer", "A complete explanation of benefits whose service lines add up to the billed total."),
]


def missing_info_letter(r, provider):
    shown = " ".join([r.title, r.summary, *r.limitations])
    asks = {"provider": [], "insurer": []}
    for phrase, who, ask in MISSING_INFO:
        if phrase in shown and ask not in asks[who]:
            asks[who].append(ask)
    names = {"provider": provider, "insurer": "your insurance company"}
    sign = {"provider": "[Account or claim number]", "insurer": "[Member ID and claim number]"}
    parts = [
        f"To {names[who]}:\n\nHello,\n\nI am reviewing my bill for this visit and need the following before I can check the balance:\n"
        + "\n".join("- " + a for a in asks[who])
        + f"\n\nThank you,\n[Your name]\n{sign[who]}"
        for who in ("provider", "insurer")
        if asks[who]
    ]
    recipient = " and ".join(names[w] for w in ("provider", "insurer") if asks[w])
    return "\n\n---\n\n".join(parts), recipient
def repeated_rows(bill, eobs):
    """Bill rows printed more times than the statement lists that exact service (same date, code,
    units and charge). Returns the descriptions and the bill rows left once the extra copies are set aside."""
    row = lambda x: (x.date, x.code or normal(x.description), tuple(sorted(x.modifiers)), x.units, x.charge)
    on_statement = Counter(row(x) for e in eobs for x in active_lines(e.lines))
    seen, kept, out = Counter(), [], []
    for x in active_lines(bill.lines):
        seen[row(x)] += 1
        if on_statement[row(x)] and seen[row(x)] > on_statement[row(x)]:
            continue
        kept.append(x)
    for k, n in seen.items():
        listed = on_statement[k]
        if listed and n > listed and not set(k[2]) & REPEAT_MODIFIERS:
            times = {1: "once", 2: "twice"}
            date = k[0].isoformat() if k[0] else "the same date"
            out.append(
                f"{k[1]} on {date} ({fmt_money(k[4])}) is billed {times.get(n, f'{n} times')}; "
                f"the statement lists it {times.get(listed, f'{listed} times')}, so the bill may include "
                f"{fmt_money(k[4] * (n - listed))} for a repeated charge"
            )
    return out, kept


def line_differences(bill, eobs):
    """Name the specific lines on which the bill and the statement disagree."""
    out, kept = repeated_rows(bill, eobs)
    bill = bill.model_copy(update={"lines": kept})
    key = lambda x: x.code or normal(x.description)


    def by_code(lines):
        d = {}
        for x in lines:
            if key(x):
                g = d.setdefault(key(x), {"dates": set(), "units": 0, "charge": 0})
                if x.date:
                    g["dates"].add(x.date)
                g["units"] += x.units
                g["charge"] += x.charge
        return d

    b, e = by_code(bill.lines), by_code([x for d in eobs for x in d.lines])
    for code in sorted(set(b) & set(e)):
        x, y = b[code], e[code]
        if x["dates"] and y["dates"] and x["dates"] != y["dates"]:
            out.append(
                f"{code} service date: bill {', '.join(sorted(d.isoformat() for d in x['dates']))} vs statement {', '.join(sorted(d.isoformat() for d in y['dates']))}"
            )
        if x["units"] != y["units"]:
            out.append(f"{code} units: bill {x['units']} vs statement {y['units']}")
        if x["charge"] != y["charge"]:
            out.append(f"{code} billed amount: bill {fmt_money(x['charge'])} vs statement {fmt_money(y['charge'])}")
    for code in sorted(set(b) - set(e)):
        out.append(f"{code} is on the bill but not on the statement")
    for code in sorted(set(e) - set(b)):
        out.append(f"{code} is on the statement but not on the bill")
    return out


def mismatch_details(bill, eobs):
    """Plain-language list of what differs between the bill and the insurance statement(s)."""
    out = []

    def show(v):
        return f"“{v}”" if v else "not found"

    for label, attr in [("Patient name", "patient"), ("Provider", "provider"), ("Claim ID", "claim"), ("Member ID", "member")]:
        for e in eobs:
            a, b = getattr(bill.identity, attr), getattr(e.identity, attr)
            if normal(a) and normal(b) and not same(attr, a, b):
                out.append(f"{label}: bill {show(a)} vs statement {show(b)}")
                break
    bd = {x.date for x in bill.lines if x.date}
    ed = {x.date for e in eobs for x in e.lines if x.date}
    if bd and ed and bd != ed:
        out.append(
            "Service dates: bill "
            + ", ".join(sorted(d.isoformat() for d in bd)[:3])
            + " vs statement "
            + ", ".join(sorted(d.isoformat() for d in ed)[:3])
        )
    key = lambda x: x.code or normal(x.description)
    bc, ec = {key(x) for x in bill.lines if key(x)}, {key(x) for e in eobs for x in e.lines if key(x)}
    if bc - ec or ec - bc:
        out.append(
            "Only on bill: "
            + (", ".join(sorted(map(str, bc - ec))[:4]) or "none")
            + "; only on statement: "
            + (", ".join(sorted(map(str, ec - bc))[:4]) or "none")
        )
    elif not out:
        bt = sum(x.charge for x in bill.lines)
        et = sum(x.charge for e in eobs for x in e.lines)
        if bt != et:
            out.append(f"Bill rows total {fmt_money(bt)} vs statement {fmt_money(et)}"
                + (" (possible repeated charge)" if len(bill.lines) > sum(len(e.lines) for e in eobs) else "")
            )
        elif len(bill.lines) != sum(len(e.lines) for e in eobs):
            out.append(
                f"Rows: bill {len(bill.lines)} vs statement {sum(len(e.lines) for e in eobs)} (possible repeated charge or missing row)"
            )
    return out
