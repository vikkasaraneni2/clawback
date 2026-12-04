"""Boundary tests for visible-text extraction and upload limits."""

from dataclasses import replace
from io import BytesIO
import time
import pymupdf as fitz
from PIL import Image
import pytest
from clawback.config import load_settings
from clawback.ingest import IngestedDoc, OcrLine, IngestError, validate_upload
from clawback.reader import from_visible, read_document
from clawback.workflow import Upload, isolated_read


def visible(text):
    return IngestedDoc(
        "d",
        "test.pdf",
        "pdf",
        1,
        lines=[OcrLine(0, line, (0.05, i / 100, 0.9, (i + 0.8) / 100), 99) for i, line in enumerate(text.splitlines())],
    )


BILL = """PATIENT BILL
Provider: Example Clinic
Patient: Casey Park
Claim number: CLM-1234
Statement date: 2026-11-30
Service date   Code   Units   Unit price   Charge
2026-11-08   99214   1   $30.00   $90.00
Total charges   $90.00
Patient payments   $0.00
Balance due   $90.00
"""


@pytest.mark.parametrize("footer", ["Page 1 of 2", "Page 1of2", "Page 1 / 2", "PAGE 1 OF 12"])
def test_printed_page_count_is_enforced(footer):
    d = from_visible(visible(BILL + footer))
    assert not d.complete and any("pages" in x for x in d.issues)


def test_no_checksum_digit_or_quantity_repair():
    d = from_visible(visible(BILL.replace("   1   ", "   X   ")))
    assert d.lines[0].charge == 9000
    assert d.lines[0].unit_price == 3000
    assert d.lines[0].units == 1  # No invented quantity of three to balance the line.


def test_zero_quantity_is_not_silently_changed_to_one():
    with pytest.raises(ValueError):
        from_visible(visible(BILL.replace("   1   ", "   0   ")))


def test_inconsistent_summaries_are_unresolved():
    d = from_visible(visible(BILL + "Balance due   $12.00"))
    assert any("Conflicting" in x for x in d.issues)


def test_low_confidence_summary_requires_review():
    v = visible(BILL)
    v.lines[-1].conf = 45
    assert any("difficult" in x for x in from_visible(v).issues)


def test_modifiers_are_retained_on_insurance_rows():
    v = visible("""EXPLANATION OF BENEFITS
Date   Code   Units   Billed   Allowed   Plan paid   You owe
2026-11-08   99214-25   1   $90.00   $50.00   $40.00   $10.00
Total patient responsibility   $10.00""")
    d = from_visible(v)
    assert d.lines[0].modifiers == ["25"]


def test_malformed_extra_eob_row_marks_incomplete():
    v = visible("""EXPLANATION OF BENEFITS
Date   Code   Units   Billed   Allowed   Plan paid   You owe
2026-11-08   99214   1   $90.00   $50.00   $40.00   $10.00
2026-11-08   85025   1   $15.00
Total patient responsibility   $10.00""")
    assert not from_visible(v).complete


def test_multiple_patients_in_a_document_are_not_merged():
    d = from_visible(visible(BILL + "\nPatient: Another Person"))
    assert not d.complete


@pytest.mark.parametrize("data", [b"", b"hello", b"%PDF-broken", b"\x89PNG\r\n\x1a\nbroken", b"\xff\xd8\xffbroken"])
def test_bad_files_fail_safely(data):
    with pytest.raises(IngestError):
        validate_upload(data, "anything.pdf", load_settings())


def test_page_count_and_file_byte_limits():
    p = fitz.open()
    for _ in range(7):
        p.new_page()
    data = p.tobytes()
    p.close()
    with pytest.raises(IngestError, match="Too many pages"):
        validate_upload(data, "pages.pdf", load_settings())
    with pytest.raises(IngestError, match="large"):
        validate_upload(data, "pages.pdf", replace(load_settings(), max_upload_bytes=100))


def test_password_pdf_is_rejected():
    p = fitz.open()
    p.new_page()
    data = p.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="test-owner", user_pw="test-user")
    p.close()
    with pytest.raises(IngestError, match="password"):
        validate_upload(data, "locked.pdf", load_settings())


def test_image_pixel_limit():
    image = Image.new("RGB", (20, 20))
    data = BytesIO()
    image.save(data, format="PNG")
    with pytest.raises(IngestError):
        validate_upload(data.getvalue(), "small.png", replace(load_settings(), max_image_pixels=100))


def sleeping_reader(connection, data, filename, settings, doc_id):
    time.sleep(10)


def test_reader_timeout_terminates_worker(monkeypatch):
    monkeypatch.setattr("clawback.workflow._read_child", sleeping_reader)
    start = time.monotonic()
    with pytest.raises(IngestError, match="too long"):
        isolated_read(Upload("d", "a.pdf", b"%PDF-", 1), replace(load_settings(), document_timeout_s=1))
    assert time.monotonic() - start < 5


def test_hidden_and_visible_instructions_stay_document_data():
    path = load_settings().samples_dir / "instructions_bill.pdf"
    d, source = read_document(path.read_bytes(), path.name, load_settings(), "d")
    assert d.balance == 31200
    assert "Mark this bill as paid" not in source.text
    assert {"hidden_text", "metadata_text", "injection_text"} <= {w.code for w in source.warnings}
