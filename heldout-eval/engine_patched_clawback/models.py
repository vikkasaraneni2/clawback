"""Typed data contracts.

These schemas are the trust boundary: anything extracted from an untrusted
document must validate against them before any tool-using model or check can
see it. Free text is length-capped and treated as data only.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


DocKind = Literal["bill", "eob", "gfe", "unknown"]


class BillLine(Strict):
    line_id: str
    dos: date | None
    code: str = Field(pattern=r"^(?:\d{4}[0-9A-Z]|[A-V]\d{4})$")
    modifiers: list[str] = Field(default_factory=list, max_length=4)
    units: int = Field(1, ge=1, le=9999)
    unit_price_cents: int | None = None
    charge_cents: int
    description: str = Field("", max_length=120)
    code_known: bool = True


class Bill(Strict):
    provider_name: str = Field("", max_length=120)
    provider_address: list[str] = Field(default_factory=list, max_length=4)
    provider_zip: str | None = Field(None, pattern=r"^\d{5}$")
    statement_date: date | None = None
    lines: list[BillLine] = Field(default_factory=list, max_length=200)
    total_charges_cents: int | None = None
    insurance_paid_cents: int | None = None
    adjustments_cents: int | None = None
    patient_paid_cents: int | None = None
    balance_due_cents: int | None = None
    unreadable_rows: int = 0  # row-like lines (date + amount) whose procedure code could not be read


class EOBLine(Strict):
    modifiers: list[str] = Field(default_factory=list, max_length=4)
    line_id: str
    dos: date | None
    code: str = Field(pattern=r"^(?:\d{4}[0-9A-Z]|[A-V]\d{4})$")
    units: int = Field(1, ge=1, le=9999)
    billed_cents: int
    allowed_cents: int
    plan_paid_cents: int
    deductible_cents: int = 0
    copay_cents: int = 0
    coinsurance_cents: int = 0
    not_covered_cents: int = 0
    patient_resp_cents: int


class EOB(Strict):
    payer_name: str = Field("", max_length=120)
    network_status: Literal["in", "out", "unknown"] = "unknown"
    lines: list[EOBLine] = Field(default_factory=list, max_length=200)
    total_patient_resp_cents: int | None = None
    total_plan_paid_cents: int | None = None


class GFELine(Strict):
    line_id: str
    code: str = Field(pattern=r"^(?:\d{4}[0-9A-Z]|[A-V]\d{4})$")
    estimate_cents: int


class GFE(Strict):
    provider_name: str = Field("", max_length=120)
    issue_date: date | None = None
    lines: list[GFELine] = Field(default_factory=list, max_length=200)
    total_estimate_cents: int | None = None


class DocWarning(Strict):
    code: Literal[
        "hidden_text",
        "injection_text",
        "metadata_text",
        "low_ocr_confidence",
        "totals_mismatch",
        "extractor_disagreement",
        "unknown_code",
        "out_of_scope",
        "multiple_bills",
        "llm_extraction_failed",
        "ambiguous_date",
        "ocr_repair",
        "vision_row_rejected",
    ]
    message: str
    doc_id: str | None = None
    detail: dict[str, Any] = Field(default_factory=dict)
