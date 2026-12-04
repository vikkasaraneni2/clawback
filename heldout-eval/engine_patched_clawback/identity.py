"""Conservative identity and claim linkage. Missing is distinct from conflicting."""

from __future__ import annotations
import re
import unicodedata
from collections import defaultdict
from dataclasses import dataclass, field
from clawback.domain import Document, Answers


def normal(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKC", value).casefold())


def name_key(value: str) -> str:
    """The same person or provider however the name is laid out: case, punctuation, word order,
    middle initials and labels such as '(In-network)' do not matter."""
    v = unicodedata.normalize("NFKC", value or "").casefold()
    v = re.sub(r"\(.*?\)|\b(?:in|out)[\s-]*(?:of[\s-]*)?network\b", " ", v)
    return " ".join(sorted(w for w in re.findall(r"[a-z0-9]+", v) if len(w) > 1))



_TITLES = {"mr", "mrs", "ms", "miss", "dr", "jr", "sr", "ii", "iii", "iv"}


def person_key(value: str) -> str:
    """Patient name as a comparable key: case, punctuation, 'Last, First' order, titles and
    initials are ignored. First and last name must still agree, so near-misses such as
    Maria/Marie or Gonzalez/Gonzales stay different."""
    text = unicodedata.normalize("NFKC", value or "").casefold()
    if "," in text:
        last, _, first = text.partition(",")
        text = first + " " + last
    tokens = [t for t in re.sub(r"[^a-z0-9 ]", " ", text).split() if t not in _TITLES]
    tokens = [t for t in tokens if len(t) > 1] or tokens
    return (tokens[0] + tokens[-1]) if tokens else ""


_NETWORK = re.compile(r"\(\s*(?:in|out)[\s-]*of?[\s-]*network\s*\)|\b(?:in|out)[\s-]*of?[\s-]*network\b", re.I)


def provider_key(value: str) -> str:
    """Provider name without network labels or parenthetical notes."""
    text = re.sub(r"\([^)]*\)", " ", value or "")
    return normal(_NETWORK.sub(" ", text))


def provider_match(a: str, b: str) -> bool:
    """Equal after cleanup, or one is the other cut short (a logo that wraps onto a second line)."""
    x, y = provider_key(a), provider_key(b)
    if not x or not y:
        return False
    short, long_ = sorted((x, y), key=len)
    return x == y or (len(short) >= 8 and long_.startswith(short))


def same_key(attr: str, value: str) -> str:
    return person_key(value) if attr == "patient" else provider_key(value) if attr == "provider" else normal(value)


def same(attr: str, a: str, b: str) -> bool:
    """Patients: first and last name agree. Providers: equal after cleanup, or one cut short. IDs: exact."""
    if attr == "patient":
        return person_key(a) == person_key(b)
    if attr == "provider":
        return provider_match(a, b)
    return normal(a) == normal(b)


def active_lines(lines):
    """Cancel exact charge/reversal pairs without guessing which other lines they amend."""
    positive = defaultdict(list)
    credits = []
    for line in lines:
        key = (
            line.date,
            line.code or normal(line.description),
            tuple(sorted(line.modifiers)),
            line.units,
            abs(line.charge),
        )
        if line.charge < 0:
            credits.append((key, line))
        else:
            positive[key].append(line)
    unmatched = []
    for key, line in credits:
        if positive.get(key):
            positive[key].pop()
        else:
            unmatched.append(line)
    return [line for group in positive.values() for line in group] + unmatched


def grouped(lines):
    groups = defaultdict(lambda: [0, 0])
    for line in active_lines(lines):
        key = (line.date, line.code or normal(line.description), tuple(sorted(line.modifiers)))
        groups[key][0] += line.units
        groups[key][1] += line.charge
    return dict(groups)


def service_key(line) -> tuple:
    # The billed amount is part of the key: a differently adjudicated or corrected
    # claim is not silently treated as an equivalent document.
    service = line.code or normal(line.description)
    return (line.date, service, tuple(sorted(line.modifiers)), line.units, line.charge)


@dataclass
class Link:
    status: str
    reason: str
    pairs: list[tuple[str, str]] = field(default_factory=list)
    user_confirmed: bool = False
    unmatched_bill: list = field(default_factory=list)
    unmatched_insurance: list = field(default_factory=list)


def link_documents(bill: Document, eobs: list[Document], answers: Answers) -> Link:
    if not eobs:
        return Link("missing", "Add the insurer’s explanation of benefits to compare what you owe.")
    # A statement that prints only totals can still be compared when the claim, patient, provider
    # and total billed all agree. The user is asked to confirm if any identifier is missing.
    totals_only = (
        bool(bill.lines)
        and all(not e.lines for e in eobs)
        and all(e.total is not None and e.responsibility is not None and e.total == bill.total for e in eobs)
    )
    if (any(not e.lines for e in eobs) and not totals_only) or not bill.lines:
        return Link("blocked", "An itemized service list is missing, so the documents cannot be matched reliably.")
    if any(not line.date or not (line.code or normal(line.description)) for d in [bill, *eobs] for line in d.lines):
        return Link(
            "blocked",
            "A service date or service description is missing. Confirm the source document before comparing balances.",
        )
    differs, claims_match = [], bool(eobs)
    for eob in eobs:
        # A matching claim number outweighs a name or member-ID difference: the user is asked, not stopped.
        same_claim = bool(normal(bill.identity.claim)) and normal(bill.identity.claim) == normal(eob.identity.claim)
        claims_match = claims_match and same_claim
        for attr, label in [
            ("patient", "patient names"),
            ("member", "member identifiers"),
            ("provider_npi", "provider identifiers"),
            ("provider", "provider names"),
        ]:
            a, b = getattr(bill.identity, attr), getattr(eob.identity, attr)
            if normal(a) and normal(b) and not same(attr, a, b):
                # A member ID is often mistyped or reissued, so it is always a question. With a matching
                # claim number, patient and provider name differences are questions too. An NPI never is.
                # Two names with no word in common are different people or providers, whatever the claim says.
                similar = attr not in ("patient", "provider") or set(name_key(a).split()) & set(name_key(b).split())
                if (same_claim or attr == "member") and attr != "provider_npi" and similar:
                    differs.append(f"the {label} differ (bill “{a}”, statement “{b}”)")
                    continue
                return Link(
                    "conflict", f"The {label} differ. These documents may concern different people or providers."
                )
        # A bill with one claim ID must not be matched to an EOB for another claim.
        a, b = normal(bill.identity.claim), normal(eob.identity.claim)
        if a and b and a != b:
            return Link("conflict", "The claim identifiers differ. Upload the matching insurance statement.")
    # Reject overlapping EOBs even when uploaded as different files/versions.
    claims = [normal(e.identity.claim) for e in eobs if e.identity.claim]
    if len(claims) != len(set(claims)):
        return Link(
            "conflict",
            "More than one insurance statement has the same claim identifier. Keep the latest final version.",
        )
    bk = grouped(bill.lines)
    ek = grouped([x for d in eobs for x in d.lines])
    if bk != ek and not totals_only:
        return Link(
            "blocked",
            "The services, dates, quantities, modifiers, or billed amounts do not match completely. A partial or different claim cannot establish a whole-bill discrepancy.",
            unmatched_bill=[
                x for x in active_lines(bill.lines) if bk.get(service_key(x)[:3]) != ek.get(service_key(x)[:3])
            ],
            unmatched_insurance=[
                x
                for e in eobs
                for x in active_lines(e.lines)
                if bk.get(service_key(x)[:3]) != ek.get(service_key(x)[:3])
            ],
        )
    # Many-to-one service rows can establish a whole-claim total. No individual
    # patient-share attribution is inferred from a nonunique row assignment.
    pairs = []
    pools = defaultdict(list)
    for e in eobs:
        for line in active_lines(e.lines):
            pools[service_key(line)].append(line.id)
    for line in active_lines(bill.lines):
        if pools[service_key(line)]:
            pairs.append((line.id, pools[service_key(line)].pop()))
    strong = not differs and all(
        name_key(bill.identity.patient)
        and same("patient", bill.identity.patient, e.identity.patient)
        and (
            (
                normal(bill.identity.provider_npi)
                and normal(bill.identity.provider_npi) == normal(e.identity.provider_npi)
            )
            or (name_key(bill.identity.provider) and same("provider", bill.identity.provider, e.identity.provider))
        )
        and normal(bill.identity.claim)
        and normal(bill.identity.claim) == normal(e.identity.claim)
        for e in eobs
    )
    if answers.same_claim is False:
        return Link("conflict", "You indicated that these documents concern different claims.")
    if not strong and answers.same_claim is not True:
        return Link(
            "confirmation",
            ("The claim numbers and services match, but " if claims_match else "The services match, but ") + "; ".join(dict.fromkeys(differs)) + ". Confirm these are the same claim."
            if differs
            else "The services match, but the visible identifiers do not fully establish that these are the same claim.",
            pairs,
        )
    return Link(
        "matched",
        "Patient, provider, claim and services match."
        if strong
        else "Services match; you confirmed the documents concern the same patient, provider and claim.",
        pairs,
        not strong,
    )
