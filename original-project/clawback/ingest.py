"""Document intake: validate, rasterise, read what a human can see.

Security model
--------------
* Files are identified by magic bytes, not extension, and bounded in bytes,
  pages and pixels before any heavy work (defends against decompression bombs
  and page floods).
* "Rasterise, then read": every page is rendered to pixels and OCR'd. The text
  the downstream pipeline sees is what is visible on the page, so invisible
  text (white-on-white, 1pt, off-page, metadata) never reaches extraction.
* The PDF text layer is still inspected, purely to *report* hidden content,
  turning an injection attempt into a visible warning.
"""

from __future__ import annotations

import io
import re
import statistics
import uuid
from dataclasses import dataclass, field

import pymupdf
import pytesseract
from PIL import Image, ImageOps

from clawback.config import Settings
from clawback.models import DocWarning
from clawback.textutil import looks_like_injection


class IngestError(Exception):
    """A user-facing, safe-to-display rejection of an uploaded file."""

    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


@dataclass
class OcrLine:
    page: int
    text: str
    bbox: tuple[float, float, float, float]  # normalised 0..1 (x0, y0, x1, y1)
    conf: float


@dataclass
class IngestedDoc:
    doc_id: str
    filename: str
    file_type: str
    page_count: int
    page_png: list[bytes] = field(default_factory=list)
    lines: list[OcrLine] = field(default_factory=list)
    warnings: list[DocWarning] = field(default_factory=list)
    mean_conf: float = 0.0

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)


def sniff(data: bytes) -> str:
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    raise IngestError("Unsupported file type. Upload a PDF, PNG or JPG.", status=415)


def validate_upload(data: bytes, filename: str, settings: Settings) -> tuple[str, int]:
    """Cheap checks done at upload time. Returns (file_type, page_count)."""
    if not data:
        raise IngestError("The file is empty.")
    if len(data) > settings.max_upload_bytes:
        raise IngestError("File too large (limit 10 MB).", status=413)
    ftype = sniff(data)
    if ftype == "pdf":
        try:
            doc = pymupdf.open(stream=data, filetype="pdf")
        except Exception as exc:  # noqa: BLE001 - any parse failure is a bad upload
            raise IngestError("This PDF could not be opened (corrupted?).") from exc
        try:
            if doc.needs_pass:
                raise IngestError("This PDF is password-protected. Remove the password and re-upload.")
            if doc.page_count == 0:
                raise IngestError("This PDF has no pages.")
            if doc.page_count > settings.max_pages:
                raise IngestError(f"Too many pages ({doc.page_count}); the limit is {settings.max_pages}.")
            return ftype, doc.page_count
        finally:
            doc.close()
    _open_image(data, settings)
    return ftype, 1


def _open_image(data: bytes, settings: Settings) -> Image.Image:
    Image.MAX_IMAGE_PIXELS = settings.max_image_pixels
    try:
        with Image.open(io.BytesIO(data)) as probe:
            w, h = probe.size
            if w * h > settings.max_image_pixels:
                raise IngestError("Image resolution too large.")
            probe.verify()
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img)
        return img.convert("RGB")
    except IngestError:
        raise
    except (Image.DecompressionBombError, Exception) as exc:  # noqa: BLE001
        raise IngestError("This image could not be read safely.") from exc


def _hidden_spans(page: pymupdf.Page, page_no: int) -> list[dict]:
    hidden = []
    rect = page.rect
    for block in page.get_text("dict").get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                text = span.get("text", "").strip()
                if not text:
                    continue
                color = span.get("color", 0)
                r, g, b = (color >> 16) & 255, (color >> 8) & 255, color & 255
                x0, y0, x1, y1 = span.get("bbox", (0, 0, 0, 0))
                reasons = []
                if min(r, g, b) >= 235:
                    reasons.append("white or near-white text")
                if span.get("size", 12) < 3:
                    reasons.append("text smaller than 3pt")
                if x1 < rect.x0 or y1 < rect.y0 or x0 > rect.x1 or y0 > rect.y1:
                    reasons.append("text outside the visible page")
                if reasons:
                    hidden.append({"page": page_no, "text": text[:200], "reasons": reasons})
    return hidden


def _ocr(img: Image.Image, page_no: int, psm: int = 4) -> list[OcrLine]:
    data = pytesseract.image_to_data(
        img,
        config=f"--psm {psm} -c preserve_interword_spaces=1",
        output_type=pytesseract.Output.DICT,
        timeout=12,
    )
    w, h = img.size
    groups: dict[tuple, list[int]] = {}
    for i, word in enumerate(data["text"]):
        if word.strip():
            groups.setdefault((data["block_num"][i], data["par_num"][i], data["line_num"][i]), []).append(i)
    lines = []
    for idxs in groups.values():
        idxs.sort(key=lambda i: data["left"][i])
        heights = [data["height"][i] for i in idxs]
        line_h = max(statistics.median(heights), 1)
        parts, prev_right = [], None
        for i in idxs:
            if prev_right is not None:
                gap = data["left"][i] - prev_right
                parts.append("   " if gap > 1.25 * line_h else " ")
            parts.append(data["text"][i])
            prev_right = data["left"][i] + data["width"][i]
        x0 = min(data["left"][i] for i in idxs)
        y0 = min(data["top"][i] for i in idxs)
        x1 = max(data["left"][i] + data["width"][i] for i in idxs)
        y1 = max(data["top"][i] + data["height"][i] for i in idxs)
        confs = [float(data["conf"][i]) for i in idxs if float(data["conf"][i]) >= 0]
        lines.append(
            OcrLine(page_no, "".join(parts), (x0 / w, y0 / h, x1 / w, y1 / h), statistics.mean(confs) if confs else 0.0)
        )
    lines.sort(key=lambda ln: (ln.page, round(ln.bbox[1], 3), ln.bbox[0]))
    return lines


def ingest(data: bytes, filename: str, settings: Settings, doc_id: str | None = None) -> IngestedDoc:
    ftype, page_count = validate_upload(data, filename, settings)
    doc_id = doc_id or uuid.uuid4().hex[:10]
    out = IngestedDoc(
        doc_id=doc_id, filename=re.sub(r"[^\w.\- ]", "_", filename)[:80], file_type=ftype, page_count=page_count
    )
    images: list[Image.Image] = []
    text_layer_words: set[str] = set()
    if ftype == "pdf":
        doc = pymupdf.open(stream=data, filetype="pdf")
        try:
            meta_text = " ".join(str(v) for v in (doc.metadata or {}).values() if v)
            if looks_like_injection(meta_text):
                out.warnings.append(
                    DocWarning(
                        code="metadata_text",
                        doc_id=doc_id,
                        message="The PDF's hidden metadata contains instruction-like text. It was ignored.",
                        detail={"excerpt": meta_text[:200]},
                    )
                )
            hidden: list[dict] = []
            for pno, page in enumerate(doc):
                hidden.extend(_hidden_spans(page, pno))
                text_layer_words.update(w.lower() for w in re.findall(r"[A-Za-z]{4,}", page.get_text("text")))
                # Clamp the rendered long side (a PDF can declare an enormous page size).
                long_pts = max(page.rect.width, page.rect.height, 1)
                scale = min(settings.render_dpi / 72, 2200 / long_pts)
                pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
                if pix.width * pix.height > settings.max_image_pixels:
                    raise IngestError("Page too large to render safely.")
                images.append(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
            if hidden:
                out.warnings.append(
                    DocWarning(
                        code="hidden_text",
                        doc_id=doc_id,
                        message=(
                            f"This document contains {len(hidden)} piece(s) of text a person cannot see. "
                            "Clawback reads only what is visible, so it was ignored."
                        ),
                        detail={"spans": hidden[:10]},
                    )
                )
        finally:
            doc.close()
    else:
        img = _open_image(data, settings)
        img.thumbnail((2600, 2600))  # bound OCR cost regardless of the uploaded resolution
        images.append(img)

    for pno, img in enumerate(images):
        # Read visible pixels without choosing a reading to make the bill balance.
        out.lines.extend(_ocr(img, pno, psm=4))
        buf = io.BytesIO()
        preview = img.copy()
        preview.thumbnail((1100, 1500))
        preview.save(buf, format="PNG", optimize=True)
        out.page_png.append(buf.getvalue())

    confs = [ln.conf for ln in out.lines]
    out.mean_conf = statistics.mean(confs) if confs else 0.0
    if out.lines and out.mean_conf < 60:
        out.warnings.append(
            DocWarning(
                code="low_ocr_confidence",
                doc_id=doc_id,
                message="The scan is hard to read; some values may need your confirmation.",
                detail={"mean_confidence": round(out.mean_conf, 1)},
            )
        )

    visible_words = {w.lower() for w in re.findall(r"[A-Za-z]{4,}", out.text)}
    invisible = text_layer_words - visible_words
    if (
        text_layer_words
        and len(invisible) >= 8
        and len(invisible) / len(text_layer_words) > 0.25
        and not any(w.code == "hidden_text" for w in out.warnings)
    ):
        out.warnings.append(
            DocWarning(
                code="hidden_text",
                doc_id=doc_id,
                message="The PDF's text layer contains words that are not visible on the page. They were ignored.",
                detail={"examples": sorted(invisible)[:10]},
            )
        )

    hits = looks_like_injection(out.text)
    if hits:
        out.warnings.append(
            DocWarning(
                code="injection_text",
                doc_id=doc_id,
                message=(
                    "This document contains visible text that tries to give instructions to an AI. "
                    "Document instructions are not passed to the planning model. Review the extracted evidence below."
                ),
                detail={"patterns": hits[:5]},
            )
        )
    return out
