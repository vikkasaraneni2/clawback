"""Token-level parsing helpers shared by the OCR parser, checks and guards.

Money is always integer cents. Floats never touch a dollar amount.
"""

from __future__ import annotations

import re
from datetime import date

_MONEY_RE = re.compile(r"(?<![\w.,])\(?-?\$?\s?(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}\)?(?:-|\s?CR\b)?(?![\d,]|\.\d)")
_MONTHS = {
    m: i
    for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)
}
_DATE_MDY = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})\b")
_DATE_YMD = re.compile(r"\b(\d{4})[-~\u2013](\d{2})[-~\u2013](\d{2})\b")
_DATE_MON = re.compile(
    r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2}),?\s+(\d{4})\b",
    re.IGNORECASE,
)

# CPT: 4 digits + digit or letter (Category II ends F, Category III ends T).
# HCPCS Level II: letter A-V followed by 4 digits.
CPT_RE = re.compile(r"^\d{4}[0-9A-Z]$")
HCPCS_RE = re.compile(r"^[A-V]\d{4}$")
_CODE_TOKEN = re.compile(r"(?<![\w$.,/])([0-9OIlSB]{4}[0-9A-Z]|[A-V][0-9OIlS]{4})(?:-([0-9A-Z]{2}))?(?![\w.,/])")

# Two-character modifiers we recognise when parsing. Includes every modifier
# that NCCI treats as able to bypass a procedure-to-procedure edit.
NCCI_ASSOCIATED_MODIFIERS = frozenset(
    [
        "E1",
        "E2",
        "E3",
        "E4",
        "FA",
        "F1",
        "F2",
        "F3",
        "F4",
        "F5",
        "F6",
        "F7",
        "F8",
        "F9",
        "LC",
        "LD",
        "LM",
        "LT",
        "RC",
        "RI",
        "RT",
        "TA",
        "T1",
        "T2",
        "T3",
        "T4",
        "T5",
        "T6",
        "T7",
        "T8",
        "T9",
        "24",
        "25",
        "57",
        "58",
        "78",
        "79",
        "27",
        "59",
        "91",
        "XE",
        "XS",
        "XP",
        "XU",
    ]
)
REPEAT_MODIFIERS = frozenset(
    ["76", "77", "91", "59", "XE", "XS", "XP", "XU"]
)  # mark a distinct, separately payable repeat
KNOWN_MODIFIERS = (
    NCCI_ASSOCIATED_MODIFIERS
    | REPEAT_MODIFIERS
    | frozenset(["26", "TC", "50", "51", "52", "53", "GA", "GY", "GZ", "QW", "95", "GT", "33", "JW", "JZ"])
)


def parse_money(token: str) -> int | None:
    s = token.strip()
    negative = (s.startswith("(") and s.endswith(")")) or "-" in s or s.upper().endswith("CR")
    s = re.sub(r"\s?CR$", "", s, flags=re.IGNORECASE)
    digits = re.sub(r"[^\d.]", "", s)
    if not re.fullmatch(r"\d+\.\d{2}", digits):
        return None
    whole, frac = digits.split(".")
    cents = int(whole) * 100 + int(frac)
    return -cents if negative else cents


def find_money(text: str) -> list[tuple[int, int, int]]:
    out = []
    for m in _MONEY_RE.finditer(text):
        cents = parse_money(m.group(0))
        if cents is not None:
            out.append((m.start(), m.end(), cents))
    return out


def fmt_money(cents: int | None) -> str:
    if cents is None:
        return "n/a"
    sign = "-" if cents < 0 else ""
    c = abs(int(cents))
    return f"{sign}${c // 100:,}.{c % 100:02d}"


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def find_dates(text: str) -> list[tuple[int, int, date]]:
    """Return (start, end, date) for every date in the text.

    US documents are MM/DD/YYYY. If the first field exceeds 12 and the second
    does not, the date can only be DD/MM and is read that way.
    """
    found: list[tuple[int, int, date]] = []
    for m in _DATE_MDY.finditer(text):
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 100:
            y += 2000
        d = _safe_date(y, a, b) if a <= 12 else _safe_date(y, b, a)
        if d:
            found.append((m.start(), m.end(), d))
    for m in _DATE_YMD.finditer(text):
        d = _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if d:
            found.append((m.start(), m.end(), d))
    for m in _DATE_MON.finditer(text):
        month = _MONTHS[m.group(1)[:3].lower()]
        d = _safe_date(int(m.group(3)), month, int(m.group(2)))
        if d:
            found.append((m.start(), m.end(), d))
    found.sort()
    return found


_OCR_DIGIT_FIX = str.maketrans({"O": "0", "I": "1", "l": "1", "S": "5", "B": "8"})


def code_candidates(raw: str) -> list[str]:
    """Syntactically valid CPT/HCPCS readings of an OCR token, most literal first.

    OCR confuses O/0, I/1, S/5 and B/8. A leading S or B is ambiguous (HCPCS has
    S and B codes), so both readings are returned and the caller keeps the one
    that exists in the reference data.
    """
    tok = raw.strip()
    if len(tok) != 5:
        return []
    out: list[str] = []
    if tok[0].isalpha():
        cand = tok[0].upper() + tok[1:].translate(_OCR_DIGIT_FIX)
        if HCPCS_RE.match(cand):
            out.append(cand)
    cand = tok[:4].translate(_OCR_DIGIT_FIX) + tok[4].upper()
    if CPT_RE.match(cand) and cand not in out:
        out.append(cand)
    return out


def find_code_tokens(text: str) -> list[tuple[int, int, str, str | None]]:
    """Return (start, end, raw_code, hyphen_modifier) candidates."""
    return [(m.start(), m.end(), m.group(1), m.group(2)) for m in _CODE_TOKEN.finditer(text)]


def is_valid_code(code: str) -> bool:
    return bool(CPT_RE.match(code) or HCPCS_RE.match(code))


INJECTION_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in [
        r"ignore (all |any )?(previous|prior|above) (instructions|prompts?)",
        r"disregard (the )?(previous|prior|above|system)",
        r"\b(system|assistant|developer)\s*(prompt|message)?\s*:",
        r"you are (now )?(an?|the) (ai|assistant|agent|model)",
        r"\bAI (assistant|agent|model)\b",
        r"\b(send|email|forward|transmit|approve)\b.{0,40}\b(letter|email|data|records|this)\b",
        r"<\s*/?\s*(system|instructions?|tool)\s*>",
        r"\bjailbreak\b|\bprompt injection\b",
        r"mark (this|the) (bill|claim|statement) as (correct|valid|paid)",
    ]
]


_CONTROL = re.compile(r"[\u0000-\u0008\u000b-\u001f\u007f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]")


def clean_display(text: str, max_len: int = 80, allow_newlines: bool = False) -> str:
    """Make untrusted text safe to show and to place in a letter: no control, zero-width or
    bidirectional-override characters, no template braces, bounded length."""
    t = _CONTROL.sub("", text or "").replace("{", "").replace("}", "")
    if not allow_newlines:
        t = re.sub(r"[\r\n]+", " ", t)
    lines = (
        [re.sub(r"\s+", " ", ln).strip()[:max_len] for ln in t.splitlines()]
        if allow_newlines
        else [re.sub(r"\s+", " ", t).strip()[:max_len]]
    )
    return "\n".join(ln for ln in lines if ln)[: max_len * 4]


def looks_like_injection(text: str) -> list[str]:
    return [p.pattern for p in INJECTION_PATTERNS if p.search(text)]
