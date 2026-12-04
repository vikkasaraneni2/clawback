"""Document facts and audit outputs. Money is represented in integer cents."""

from __future__ import annotations

from datetime import date as Date
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

MAX_CENTS = 1_000_000_000


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


class Evidence(Record):
    doc_id: str
    page: int = Field(ge=0)
    bbox: tuple[float, float, float, float]
    text: str = Field(max_length=700)
    source: Literal["ocr", "user"] = "ocr"


class Identity(Record):
    # These values stay in the local process. They never enter model messages.
    patient: str = ""
    member: str = ""
    claim: str = ""
    provider: str = ""
    provider_npi: str = ""
    account: str = ""


class Line(Record):
    id: str
    date: Date | None = None
    code: str = ""
    description: str = Field(default="", max_length=160)
    modifiers: list[str] = Field(default_factory=list)
    units: int = Field(default=1, ge=1, le=9999)
    charge: int = Field(ge=-MAX_CENTS, le=MAX_CENTS)
    unit_price: int | None = Field(default=None, ge=-MAX_CENTS, le=MAX_CENTS)
    allowed: int | None = Field(default=None, ge=0, le=MAX_CENTS)
    plan_paid: int | None = Field(default=None, ge=0, le=MAX_CENTS)
    responsibility: int | None = Field(default=None, ge=0, le=MAX_CENTS)
    evidence: Evidence | None = None


class Document(Record):
    id: str
    filename: str
    kind: Literal["bill", "eob", "gfe", "unknown"]
    sha256: str = ""
    identity: Identity = Field(default_factory=Identity)
    date: Date | None = None
    currency: str = "USD"
    network: Literal["in", "out", "unknown"] = "unknown"
    status: Literal["final", "pending", "denied", "unknown"] = "unknown"
    lines: list[Line] = Field(default_factory=list, max_length=150)
    total: int | None = Field(default=None, ge=-MAX_CENTS, le=MAX_CENTS)
    balance: int | None = Field(default=None, ge=-MAX_CENTS, le=MAX_CENTS)
    insurance_paid: int | None = Field(default=None, ge=0, le=MAX_CENTS)
    adjustments: int | None = Field(default=None, ge=-MAX_CENTS, le=MAX_CENTS)
    patient_paid: int | None = Field(default=None, ge=0, le=MAX_CENTS)
    responsibility: int | None = Field(default=None, ge=0, le=MAX_CENTS)
    prior_balance: int | None = Field(default=None, ge=-MAX_CENTS, le=MAX_CENTS)
    issues: list[str] = Field(default_factory=list)
    evidence: dict[str, Evidence] = Field(default_factory=dict)
    reviewed: bool = False
    complete: bool = True
    # Every dollar amount printed on the document (cents -> the line it is on). Used only to check a
    # number the user types in against the page; never used to choose a number.
    page_amounts: dict[int, Evidence] = Field(default_factory=dict)


class Answers(Record):
    same_claim: bool | None = None
    final_eob: bool | None = None
    network: Literal["in", "out", "unknown"] = "unknown"
    # Each confirmation is made by the user, tied to the current document set.
    amounts_reviewed: bool = False
    payments_confirmed: bool = False
    patient_paid: int | None = Field(default=None, ge=0, le=MAX_CENTS)
    # Numbers the user corrected after checking them against the page: "<doc_id>:<field>" -> cents.
    corrections: dict[str, int] = Field(default_factory=dict, max_length=20)
    # The user confirmed typed-in numbers that we could not find printed on the page.
    typed_confirmed: bool = False


class Finding(Record):
    id: str
    kind: str
    level: Literal["discrepancy", "review", "information"]
    title: str
    explanation: str
    amount: int | None = None
    evidence: list[Evidence] = Field(default_factory=list)
    action: str
    rule: str = ""
    assumptions: list[str] = Field(default_factory=list)


class Check(Record):
    key: str
    label: str
    status: Literal["passed", "needs_review", "blocked", "not_applicable"]
    detail: str


class Question(Record):
    key: Literal["same_claim", "final_eob", "network", "amounts_reviewed", "patient_paid", "typed_confirmed"]
    title: str
    detail: str
    choices: list[dict[str, str]] = Field(default_factory=list)


class Reconciliation(Record):
    bill_balance: int
    eob_responsibility: int
    patient_paid: int
    remaining: int
    difference: int
    document_ids: list[str]
    assumptions: list[str] = Field(default_factory=list)


class Report(Record):
    version: str = "2.0"
    status: Literal["ready", "needs_review", "blocked", "incomplete"]
    title: str
    summary: str
    amount: int | None = None
    amount_label: str = "Difference to ask billing about"
    findings: list[Finding] = Field(default_factory=list)
    checks: list[Check] = Field(default_factory=list)
    questions: list[Question] = Field(default_factory=list)
    reconciliation: Reconciliation | None = None
    next_action: str = ""
    letter: str = ""
    recipient: str = "Provider billing office"
    created_on: Date
    documents: list[dict] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    reference_sources: list[dict[str, str]] = Field(default_factory=list)
