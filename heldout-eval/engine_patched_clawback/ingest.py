from __future__ import annotations
from dataclasses import dataclass,field
from clawback.models import DocWarning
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


def ingest(*args): raise RuntimeError("Use the browser reader")
