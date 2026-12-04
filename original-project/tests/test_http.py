from dataclasses import replace
import time
import pymupdf as fitz
import pytest
from fastapi.testclient import TestClient
from clawback.config import load_settings
from clawback.web.app import create_app, cents
from tests.cases import base


def reader(upload, settings):
    docs = base()
    d = docs[0] if "bill" in upload.filename else docs[1]
    d.id = upload.id
    d.filename = upload.filename
    for line in d.lines:
        line.id = upload.id + ":" + line.id
    return d, [], []


@pytest.fixture
def pair():
    app = create_app(provider=None, reader=reader)
    with TestClient(app) as client:
        client.headers["X-Clawback"] = "1"
        client.get("/api/meta")
        yield app, client


def done(c):
    for _ in range(100):
        data = c.get("/api/state").json()
        if data["status"] != "running":
            return data
        time.sleep(0.01)
    raise AssertionError("Timed out")


def run(c):
    assert c.post("/api/samples/difference").status_code == 200
    assert c.post("/api/run").status_code == 200
    return done(c)


def test_end_to_end_http_and_exports(pair):
    app, c = pair
    s = run(c)
    assert s["report"]["amount"] == 24800
    assert c.get("/api/export/json").json()["report"]["amount"] == 24800
    pdf = c.get("/api/export/pdf")
    assert pdf.status_code == 200 and pdf.content[:5] == b"%PDF-"
    with fitz.open(stream=pdf.content, filetype="pdf") as d:
        assert "$248.00" in "".join(p.get_text() for p in d)
    assert c.get("/api/export/letter").status_code == 200


def test_server_approval_forgery_replay_and_revision(pair):
    app, c = pair
    s = run(c)
    rev = s["revision"]
    digest = s["draft"]["payload_sha256"]
    assert c.post("/api/send", json={"token": "forged", "revision": rev}).status_code == 409
    assert c.post("/api/approve", json={"payload_sha256": "0" * 64, "revision": rev}).status_code == 409
    approval = c.post("/api/approve", json={"payload_sha256": digest, "revision": rev}).json()["token"]
    assert c.post("/api/send", json={"token": approval, "revision": rev}).status_code == 200
    assert c.post("/api/send", json={"token": approval, "revision": rev}).status_code == 409


def test_cross_session_reads_and_tokens(pair):
    app, c = pair
    s = run(c)
    token = c.post(
        "/api/approve", json={"payload_sha256": s["draft"]["payload_sha256"], "revision": s["revision"]}
    ).json()["token"]
    with TestClient(app) as other:
        other.headers["X-Clawback"] = "1"
        other.get("/api/meta")
        assert other.get("/api/state").json()["report"] is None
        assert other.get("/api/export/json").status_code == 409
        assert other.post("/api/send", json={"token": token, "revision": 0}).status_code == 409
        assert other.get("/api/documents/" + s["documents"][0]["id"] + "/page/0.png").status_code == 404


def test_edits_invalidate_draft_and_are_atomic(pair):
    app, c = pair
    s = run(c)
    rev = s["revision"]
    doc = s["documents"][0]["id"]
    token = c.post("/api/approve", json={"payload_sha256": s["draft"]["payload_sha256"], "revision": rev}).json()[
        "token"
    ]
    bad = c.post(
        "/api/review",
        json={
            "revision": rev,
            "confirm": True,
            "edits": [
                {"doc_id": doc, "field": "balance", "value": "64.00"},
                {"doc_id": doc, "field": "patient_paid", "value": "-5.00"},
            ],
        },
    )
    assert bad.status_code == 422
    assert c.get("/api/state").json()["documents"][0]["facts"]["balance"] == 31200
    changed = c.post(
        "/api/review",
        json={"revision": rev, "confirm": True, "edits": [{"doc_id": doc, "field": "balance", "value": "64.00"}]},
    )
    assert changed.status_code == 200
    new = done(c)
    assert new["report"]["amount"] == 0
    assert c.post("/api/send", json={"token": token, "revision": rev}).status_code == 409
    snap = c.get("/api/export/json").json()
    assert len(snap["edits"]) == 1


def test_csrf_and_cross_origin(pair):
    app, c = pair
    assert c.post("/api/run", headers={"X-Clawback": ""}).status_code == 403
    assert c.post("/api/run", headers={"Origin": "https://other.example"}).status_code == 403


def test_invalid_upload_and_duplicate_file(pair):
    app, c = pair
    assert c.post("/api/upload", files=[("files", ("fake.pdf", b"not a PDF"))]).status_code == 415
    p = load_settings().samples_dir / "difference_bill.pdf"
    data = p.read_bytes()
    assert c.post("/api/upload", files=[("files", ("a.pdf", data)), ("files", ("b.pdf", data))]).status_code == 422


def test_oversized_body_without_content_length(pair):
    app, c = pair
    app.state.settings  # The ASGI limiter counts streamed bytes, not only the header.
    small = create_app(settings=replace(load_settings(), max_upload_bytes=100), provider=None, reader=reader)
    with TestClient(small) as x:
        x.headers["X-Clawback"] = "1"
        x.get("/api/meta")
        r = x.post(
            "/api/upload",
            content=iter([b"x" * 60000, b"x" * 60000]),
            headers={"Content-Type": "application/octet-stream"},
        )
        assert r.status_code == 413


def test_delete_and_expiry_remove_access(pair):
    app, c = pair
    run(c)
    assert c.delete("/api/session").status_code == 200
    assert c.get("/api/state").status_code == 404
    c.get("/api/meta")
    for s in app.state.reviews.values():
        s.touched = 0
    assert c.get("/api/state").status_code == 404


@pytest.mark.parametrize("value", ["nan", "inf", "1e9", "1.234", "1,2.00", "-1.00", "999999999999.00"])
def test_invalid_payment_values(value):
    with pytest.raises(ValueError):
        cents(value, True)


def test_two_people_can_review_on_same_network(pair):
    app, c = pair
    # Concurrency is bounded globally and by session, not locked to a single user per shared IP.
    with TestClient(app) as other:
        other.headers["X-Clawback"] = "1"
        other.get("/api/meta")
        assert c.post("/api/samples/difference").status_code == 200
        assert other.post("/api/samples/difference").status_code == 200
        assert c.post("/api/run").status_code == 200
        assert other.post("/api/run").status_code == 200
        assert done(c)["report"]["amount"] == done(other)["report"]["amount"] == 24800


def test_slow_body_and_body_concurrency_have_bounds():
    import asyncio
    from clawback.web.app import BodyLimit

    reached = []

    async def inner(scope, receive, send):
        reached.append(True)

    async def slow_receive():
        await asyncio.sleep(1)
        return {"type": "http.request", "body": b"x"}

    messages = []

    async def send(message):
        messages.append(message)

    limited = BodyLimit(inner, 100, timeout_s=0.01, max_readers=1)
    scope = {"type": "http", "method": "POST"}
    asyncio.run(limited(scope, slow_receive, send))
    assert messages[0]["status"] == 408 and not reached
    messages.clear()
    assert limited.slots.acquire(False)
    asyncio.run(limited(scope, slow_receive, send))
    assert messages[0]["status"] == 429 and not reached
    limited.slots.release()


def test_real_uploaded_files_run_through_isolated_ocr():
    app = create_app(provider=None)
    folder = load_settings().samples_dir
    with TestClient(app) as c:
        c.headers["X-Clawback"] = "1"
        c.get("/api/meta")
        files = [
            ("files", (name, (folder / name).read_bytes(), "application/pdf"))
            for name in ["difference_bill.pdf", "difference_eob.pdf"]
        ]
        assert c.post("/api/upload", files=files).status_code == 200
        assert c.post("/api/run").status_code == 200
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            s = c.get("/api/state").json()
            if s["status"] != "running":
                break
            time.sleep(0.05)
        assert s["status"] == "done" and s["report"]["amount"] == 24800
        source = c.get("/api/documents/" + s["documents"][0]["id"] + "/page/0.png")
        assert source.status_code == 200 and source.content.startswith(b"\x89PNG")
