"""Session-isolated HTTP application. External sending is deliberately sandboxed."""

from __future__ import annotations
import asyncio
import hashlib
import json
import re
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request, Response, UploadFile, File
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from clawback.config import load_settings, PACKAGE_DIR
from clawback.domain import Answers, MAX_CENTS
from clawback.ingest import validate_upload, IngestError
from clawback.llm import make_provider
from clawback.packet import review_pdf, snapshot
from clawback.security import ApprovalManager, ApprovalError, RateLimiter
from clawback.textutil import clean_display
from clawback.workflow import Review, Upload, Workflow

STATIC = PACKAGE_DIR / "web" / "static"
COOKIE = "cb_session"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AnswerInput(Input):
    key: str = Field(max_length=30)
    value: str = Field(max_length=40)
    revision: int


class Edit(Input):
    doc_id: str = Field(max_length=40)
    line_id: str | None = Field(default=None, max_length=80)
    field: str = Field(max_length=40)
    value: str = Field(max_length=180)


class ReviewInput(Input):
    edits: list[Edit] = Field(default_factory=list, max_length=250)
    confirm: bool = False
    revision: int


class ApprovalInput(Input):
    payload_sha256: str = Field(min_length=64, max_length=64)
    revision: int


class SendInput(Input):
    token: str = Field(max_length=600)
    revision: int


def cents(value, nonnegative=False):
    value = value.strip().replace("$", "")
    if not re.fullmatch(r"-?(?:\d+|\d{1,3}(?:,\d{3})+)\.\d{2}", value):
        raise ValueError("Enter an amount with two decimal places, such as 25.00.")
    negative = value.startswith("-")
    a, b = value.lstrip("-").replace(",", "").split(".")
    n = (int(a) * 100 + int(b)) * (-1 if negative else 1)
    if abs(n) > MAX_CENTS or (nonnegative and n < 0):
        raise ValueError("The amount is outside the supported range.")
    return n


class BodyLimit:
    """Bound bytes, receiving time and concurrent body buffers before multipart parsing."""

    def __init__(self, app, limit, timeout_s=30, max_readers=6):
        self.app, self.limit, self.timeout_s = app, limit, timeout_s
        self.slots = threading.BoundedSemaphore(max_readers)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH"}:
            return await self.app(scope, receive, send)
        if not self.slots.acquire(blocking=False):
            return await JSONResponse({"detail": "Uploads are busy. Please try again shortly."}, 429)(
                scope, receive, send
            )
        try:
            chunks, size = [], 0
            deadline = time.monotonic() + self.timeout_s
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return await JSONResponse({"detail": "The upload took too long."}, 408)(scope, receive, send)
                try:
                    message = await asyncio.wait_for(receive(), timeout=remaining)
                except TimeoutError:
                    return await JSONResponse({"detail": "The upload took too long."}, 408)(scope, receive, send)
                if message["type"] == "http.disconnect":
                    return
                part = message.get("body", b"")
                size += len(part)
                if size > self.limit:
                    return await JSONResponse({"detail": "The upload is too large."}, 413)(scope, receive, send)
                chunks.append(part)
                if not message.get("more_body"):
                    break
            body = b"".join(chunks)
            chunks.clear()
            sent = False

            async def replay():
                nonlocal sent
                if not sent:
                    sent = True
                    return {"type": "http.request", "body": body, "more_body": False}
                return await receive()

            return await self.app(scope, replay, send)
        finally:
            self.slots.release()


def create_app(settings=None, provider="auto", reader=None):
    settings = settings or load_settings()
    config_error = ""
    if provider == "auto":
        try:
            provider = make_provider(settings)
        except (ValueError, ImportError):
            provider = None
            config_error = "Model access is not configured. Local checks remain available."
    workflow = Workflow(settings, provider, **({"reader": reader} if reader else {}))
    approvals = ApprovalManager(settings.secret_key)
    limiter = RateLimiter()
    reviews = {}
    lock = threading.RLock()
    active = set()
    pool = ThreadPoolExecutor(max_workers=settings.max_concurrent_runs)
    stop = threading.Event()
    app = FastAPI(title="Clawback", version="2.0.0", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(BodyLimit, limit=settings.max_upload_bytes * settings.max_files + 100_000)
    app.state.reviews = reviews
    app.state.workflow = workflow
    app.state.settings = settings

    def expire():
        now = time.time()
        with lock:
            for sid in list(reviews):
                s = reviews[sid]
                if now - s.touched > settings.session_ttl_s and s.status != "running":
                    s.deleted = True
                    reviews.pop(sid, None)
            budget = sum(len(u.data) + sum(map(len, u.preview)) for s in reviews.values() for u in s.uploads)
            for s in sorted(reviews.values(), key=lambda x: x.touched):
                if budget < 250_000_000 and len(reviews) < settings.max_sessions:
                    break
                if s.status == "running":
                    continue
                budget -= sum(len(u.data) + sum(map(len, u.preview)) for u in s.uploads)
                s.deleted = True
                reviews.pop(s.id, None)

    def janitor():
        while not stop.wait(30):
            expire()

    threading.Thread(target=janitor, daemon=True).start()

    @app.on_event("shutdown")
    def shutdown():
        stop.set()
        pool.shutdown(wait=False, cancel_futures=True)

    def ip(request):
        # Proxy headers are accepted only when an operator explicitly enables trust.
        f = request.headers.get("x-forwarded-for", "") if settings.trust_proxy else ""
        return f.split(",")[-1].strip() if f else request.client.host if request.client else "local"

    def limit(request, bucket, rate=30, burst=12):
        if not limiter.allow(ip(request), bucket, rate, burst):
            raise HTTPException(429, "Please wait a moment before trying again.")

    def session(request, response=None, create=False):
        sid = request.cookies.get(COOKIE)
        with lock:
            s = reviews.get(sid)
            if s and time.time() - s.touched > settings.session_ttl_s and s.status != "running":
                reviews.pop(sid, None)
                s.deleted = True
                s = None
            if not s:
                if not create:
                    raise HTTPException(404, "This session has expired. Reload the page.")
                limit(request, "sessions", 60, 30)
                expire()
                if len(reviews) >= settings.max_sessions:
                    raise HTTPException(503, "The reviewer is busy. Please try again shortly.")
                s = Review(secrets.token_urlsafe(24))
                reviews[s.id] = s
                response.set_cookie(
                    COOKIE,
                    s.id,
                    httponly=True,
                    secure=settings.secure_cookies,
                    samesite="strict",
                    max_age=settings.session_ttl_s,
                )
            s.touched = time.time()
            return s

    def idle(s):
        if s.status == "running":
            raise HTTPException(409, "Wait for the current review to finish.")

    def revision(s, value):
        if value != s.revision:
            raise HTTPException(409, "This review changed. Refresh it before continuing.")

    def begin(s):
        with lock:
            if len(active) >= settings.max_concurrent_runs:
                raise HTTPException(429, "All reviewers are busy. Please try again shortly.")
            if s.id in active:
                raise HTTPException(409, "This review is already running.")
            if s.run_count >= settings.max_runs_per_session:
                raise HTTPException(429, "This session reached its review limit. Start a new session.")
            active.add(s.id)
            s.status = "running"
            s.run_count += 1

        def work():
            try:
                workflow.run(s)
            finally:
                with lock:
                    active.discard(s.id)

        pool.submit(work)

    @app.middleware("http")
    async def guard(request, call_next):
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and request.url.path.startswith("/api/"):
            if request.headers.get("x-clawback") != "1":
                return JSONResponse({"detail": "Missing request header."}, 403)
            origin = request.headers.get("origin")
            if origin and origin != str(request.base_url).rstrip("/"):
                return JSONResponse({"detail": "Cross-origin writes are not allowed."}, 403)
        response = await call_next(request)
        response.headers.update(
            {
                "Content-Security-Policy": "default-src 'self'; img-src 'self' blob: data:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Cache-Control": "no-store",
                "X-Frame-Options": "DENY",
            }
        )
        return response

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/healthz")
    def health():
        return {"ok": True, "version": "2.0.0"}

    @app.get("/api/meta")
    def meta(request: Request, response: Response):
        session(request, response, True)
        return {
            "version": "2.0.0",
            "model_configured": provider is not None,
            "model": getattr(provider, "model", None),
            "configuration_note": config_error,
            "max_files": settings.max_files,
            "max_pages": settings.max_pages,
            "max_upload_mb": settings.max_upload_bytes // 1024 // 1024,
            "sending": "sandbox",
        }

    @app.get("/api/samples")
    def samples():
        p = settings.samples_dir / "manifest.json"
        return (
            [
                {k: v for k, v in x.items() if k in {"id", "title", "description", "tag"}}
                for x in json.loads(p.read_text())
            ]
            if p.exists()
            else []
        )

    @app.post("/api/samples/{sample_id}")
    def sample(sample_id: str, request: Request, response: Response):
        limit(request, "uploads")
        s = session(request, response, True)
        entries = json.loads((settings.samples_dir / "manifest.json").read_text())
        entry = next((x for x in entries if x["id"] == sample_id), None)
        if not entry:
            raise HTTPException(404, "Sample not found.")
        with s.lock:
            idle(s)
            staged = []
            for name in entry["files"]:
                p = (settings.samples_dir / name).resolve()
                if not p.is_relative_to(settings.samples_dir.resolve()):
                    raise HTTPException(400, "Invalid sample path.")
                data = p.read_bytes()
                _, pages = validate_upload(data, name, settings)
                staged.append(Upload(secrets.token_hex(6), name, data, pages))
            s.uploads = staged
            s.answers = Answers()
            s.edits.clear()
            s.invalidate()
        return {"ok": True}

    @app.post("/api/upload")
    async def upload(request: Request, response: Response, files: list[UploadFile] = File(...)):
        limit(request, "uploads")
        s = session(request, response, True)
        if not 1 <= len(files) <= settings.max_files:
            raise HTTPException(422, "Upload one to four documents.")
        staged = []
        digests = set()
        pages_total = 0
        for f in files:
            data = await f.read(settings.max_upload_bytes + 1)
            await f.close()
            try:
                _, pages = validate_upload(data, f.filename or "document", settings)
            except IngestError as exc:
                raise HTTPException(exc.status, str(exc)) from exc
            digest = hashlib.sha256(data).hexdigest()
            if digest in digests:
                raise HTTPException(422, "The same document appears twice. Remove the duplicate.")
            digests.add(digest)
            pages_total += pages
            if pages_total > 12:
                raise HTTPException(422, "Upload at most twelve pages across all documents.")
            name = clean_display(Path((f.filename or "document").replace("\\", "/")).name, 80)
            staged.append(Upload(secrets.token_hex(6), name, data, pages))
        with s.lock:
            idle(s)
            s.uploads = staged
            s.answers = Answers()
            s.edits.clear()
            s.invalidate()
        expire()
        return {"ok": True}

    @app.post("/api/run")
    def run(request: Request):
        limit(request, "runs", 60, 18)
        s = session(request)
        with s.lock:
            idle(s)
            if not s.uploads:
                raise HTTPException(422, "Add a bill or open an example first.")
            s.invalidate()
            begin(s)
        return {"ok": True}

    @app.post("/api/answer")
    def answer(body: AnswerInput, request: Request):
        limit(request, "answers", 30, 15)
        s = session(request)
        with s.lock:
            idle(s)
            revision(s, body.revision)
            if not s.report or body.key not in {q.key for q in s.report.questions}:
                raise HTTPException(409, "That question is not pending.")
            update = {}
            try:
                if body.key in {"same_claim", "final_eob", "amounts_reviewed"}:
                    if body.value not in {"true", "false"}:
                        raise ValueError("Choose one of the available answers.")
                    update[body.key] = body.value == "true"
                elif body.key == "network":
                    if body.value not in {"in", "out", "unknown"}:
                        raise ValueError("Choose a network status.")
                    update["network"] = body.value
                elif body.key == "patient_paid":
                    update = {"patient_paid": cents(body.value, True), "payments_confirmed": True}
                else:
                    raise ValueError("Unknown question.")
                s.answers = Answers.model_validate({**s.answers.model_dump(), **update})
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            s.invalidate()
            begin(s)
        return {"ok": True}

    @app.post("/api/review")
    def review(body: ReviewInput, request: Request):
        limit(request, "edits", 20, 10)
        s = session(request)
        with s.lock:
            idle(s)
            revision(s, body.revision)
            # Stage all edits before committing. A bad last field cannot leave earlier edits applied.
            docs = {u.id: u.document.model_copy(deep=True) for u in s.uploads if u.document}
            changes = []
            for e in body.edits:
                d = docs.get(e.doc_id)
                if d is None:
                    raise HTTPException(422, "Document not found.")
                target = next((x for x in d.lines if x.id == e.line_id), None) if e.line_id else d
                if target is None:
                    raise HTTPException(422, "Service row not found.")
                allowed = (
                    {"charge", "unit_price", "responsibility", "allowed", "plan_paid", "date", "units"}
                    if e.line_id
                    else {"balance", "total", "insurance_paid", "adjustments", "patient_paid", "responsibility", "date"}
                )
                if e.field not in allowed:
                    raise HTTPException(422, "That field is not editable.")
                try:
                    if e.field == "date":
                        value = date.fromisoformat(e.value)
                    elif e.field == "units":
                        if not re.fullmatch(r"[1-9]\d{0,3}", e.value):
                            raise ValueError("Use a whole-number quantity from 1 to 9999.")
                        value = int(e.value)
                    else:
                        value = cents(
                            e.value,
                            e.field in {"patient_paid", "insurance_paid", "responsibility", "allowed", "plan_paid"},
                        )
                    old = getattr(target, e.field)
                    setattr(target, e.field, value)
                except ValueError as exc:
                    raise HTTPException(422, str(exc)) from exc
                if old != value:
                    changes.append(
                        {
                            "doc_id": e.doc_id,
                            "line_id": e.line_id,
                            "field": e.field,
                            "before": str(old),
                            "after": str(value),
                            "source": "user",
                            "at": time.time(),
                        }
                    )
                    if e.line_id and target.evidence:
                        target.evidence.source = "user"
                    elif e.field in d.evidence:
                        d.evidence[e.field].source = "user"
            for u in s.uploads:
                if u.id in docs:
                    u.document = docs[u.id]
                    if body.confirm:
                        u.document.reviewed = True
            s.edits.extend(changes)
            s.answers = Answers(amounts_reviewed=body.confirm)
            s.invalidate()
            begin(s)
        return {"ok": True}

    @app.get("/api/state")
    def state(request: Request):
        s = session(request)
        return {
            "status": s.status,
            "revision": s.revision,
            "mode": s.mode,
            "error": s.error,
            "events": list(s.events),
            "documents": [
                {
                    "id": u.id,
                    "filename": u.filename,
                    "pages": u.pages,
                    "facts": u.document.model_dump(mode="json") if u.document else None,
                    "warnings": u.warnings,
                }
                for u in s.uploads
            ],
            "report": s.report.model_dump(mode="json") if s.report else None,
            "question_key": s.question_key,
            "draft": {
                "id": s.draft.draft_id,
                "text": s.draft.text,
                "recipient": s.draft.recipient,
                "payload_sha256": s.draft.payload_sha256,
                "status": s.draft.status,
            }
            if s.draft
            else None,
            "outbox": s.outbox,
            "usage": {
                "elapsed_s": s.elapsed_s,
                "llm_calls": s.llm_calls,
                "tokens_in": s.tokens_in,
                "tokens_out": s.tokens_out,
            },
        }

    @app.get("/api/documents/{doc_id}/page/{page}.png")
    def image(doc_id: str, page: int, request: Request):
        s = session(request)
        u = next((u for u in s.uploads if u.id == doc_id), None)
        if u is None or not 0 <= page < len(u.preview):
            raise HTTPException(404, "Page not found.")
        return Response(u.preview[page], media_type="image/png")

    @app.get("/api/export/{kind}")
    def export(kind: str, request: Request):
        limit(request, "exports", 15, 8)
        s = session(request)
        with s.lock:
            idle(s)
            if s.report is None:
                raise HTTPException(409, "Finish a review first.")
            if kind == "pdf":
                data, media, name = review_pdf(s), "application/pdf", "Clawback_review.pdf"
            elif kind == "json":
                data, media, name = (
                    json.dumps(snapshot(s), indent=2).encode(),
                    "application/json",
                    "Clawback_review.json",
                )
            elif kind == "letter" and s.draft:
                data, media, name = s.draft.text.encode(), "text/plain; charset=utf-8", "Billing_inquiry.txt"
            else:
                raise HTTPException(404, "Export not found.")
        return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.post("/api/approve")
    def approve(body: ApprovalInput, request: Request):
        limit(request, "actions")
        s = session(request)
        with s.lock:
            idle(s)
            revision(s, body.revision)
            if not s.draft:
                raise HTTPException(409, "No draft is available.")
            try:
                token = approvals.issue(s.id, s.draft, body.payload_sha256)
            except ApprovalError as exc:
                raise HTTPException(409, str(exc)) from exc
        return {"token": token, "sandbox": True}

    @app.post("/api/send")
    def send(body: SendInput, request: Request):
        limit(request, "actions")
        s = session(request)
        with s.lock:
            idle(s)
            revision(s, body.revision)
            if not s.draft:
                raise HTTPException(409, "No draft is available.")
            try:
                approvals.consume(s.id, s.draft, body.token)
            except ApprovalError as exc:
                raise HTTPException(409, str(exc)) from exc
            s.outbox.append({"recipient": s.draft.recipient, "text": s.draft.text, "at": time.time(), "sandbox": True})
        return {"ok": True, "message": "Saved to the sandbox outbox. Nothing was sent to a provider."}

    @app.delete("/api/session")
    def delete(request: Request, response: Response):
        s = session(request)
        with lock:
            s.deleted = True
            reviews.pop(s.id, None)
        response.delete_cookie(COOKIE)
        return {"ok": True}

    return app


if __name__ == "__main__":
    import os, uvicorn, argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=os.environ.get("CLAWBACK_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    args, _ = parser.parse_known_args()
    uvicorn.run(create_app(), host=args.host, port=args.port)
