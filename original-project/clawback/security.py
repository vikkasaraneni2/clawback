"""Single-use approval tokens and bounded request rate limiting."""

from __future__ import annotations
import base64
import hashlib
import hmac
import secrets
import threading
import time
from dataclasses import dataclass, field


class ApprovalError(Exception):
    pass


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class Draft:
    draft_id: str
    kind: str
    recipient: str
    text: str
    created: float = field(default_factory=time.time)
    status: str = "awaiting_approval"  # -> approved -> sent
    nonces: set[str] = field(default_factory=set)

    @property
    def payload_sha256(self) -> str:
        return sha256_text(self.recipient + "\n\n" + self.text)


class ApprovalManager:
    """Single-use, expiring HMAC tokens bound to session, draft, recipient and exact text.

    The gate lives on the server. Neither the model nor a client that skips the
    UI can send anything without a token, and a token stops working if a single
    character of the letter or recipient changes after approval (no TOCTOU).
    """

    TTL_S = 600

    def __init__(self, secret: bytes):
        self._secret = secret
        self._lock = threading.Lock()

    def _sign(self, msg: str) -> str:
        return hmac.new(self._secret, msg.encode(), hashlib.sha256).hexdigest()

    def issue(self, session_id: str, draft: Draft, displayed_sha256: str) -> str:
        if draft.status == "sent":
            raise ApprovalError("This letter has already been saved.")
        if not hmac.compare_digest(displayed_sha256, draft.payload_sha256):
            raise ApprovalError("The letter you approved is not the current version. Reload and review it again.")
        nonce = secrets.token_urlsafe(12)
        exp = int(time.time()) + self.TTL_S
        msg = f"{session_id}|{draft.draft_id}|{draft.payload_sha256}|{nonce}|{exp}"
        draft.nonces.add(nonce)
        draft.status = "approved"
        return base64.urlsafe_b64encode(msg.encode()).decode() + "." + self._sign(msg)

    def consume(self, session_id: str, draft: Draft, token: str) -> None:
        try:
            b64, sig = token.rsplit(".", 1)
            msg = base64.urlsafe_b64decode(b64.encode()).decode()
            sid, did, digest, nonce, exp = msg.split("|")
        except Exception as exc:  # noqa: BLE001
            raise ApprovalError("Malformed approval token.") from exc
        if not hmac.compare_digest(sig, self._sign(msg)):
            raise ApprovalError("Invalid approval token.")
        if sid != session_id or did != draft.draft_id:
            raise ApprovalError("This approval token belongs to a different session or letter.")
        if int(exp) < time.time():
            raise ApprovalError("This approval has expired. Approve the letter again.")
        if not hmac.compare_digest(digest, draft.payload_sha256):
            raise ApprovalError("The letter changed after it was approved. Review and approve it again.")
        with self._lock:  # check-and-consume is atomic: a double-click or race cannot save twice
            if draft.status == "sent":
                raise ApprovalError("This letter has already been saved.")
            if nonce not in draft.nonces:
                raise ApprovalError("This approval token has already been used.")
            draft.nonces.discard(nonce)
            draft.status = "sent"


# --------------------------------------------------------------------------- rate limiting


class RateLimiter:
    """Token bucket per (client, bucket name). Thread-safe, in-memory."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state: dict[tuple[str, str], tuple[float, float]] = {}

    def allow(self, client: str, bucket: str, rate_per_min: float, burst: int) -> bool:
        now = time.monotonic()
        key = (client, bucket)
        with self._lock:
            tokens, last = self._state.get(key, (float(burst), now))
            tokens = min(float(burst), tokens + (now - last) * rate_per_min / 60.0)
            if tokens < 1.0:
                self._state[key] = (tokens, now)
                return False
            self._state[key] = (tokens - 1.0, now)
            if len(self._state) > 50_000:
                self._state.clear()
            return True
