import json
from clawback.config import load_settings
from clawback.workflow import Review, Upload, Workflow
from clawback.llm import ScriptedProvider, LLMResponse, ToolCall, LLMUnavailable
from tests.cases import base, TODAY


def review(docs=None):
    s = Review("test-session")
    s.uploads = [Upload(d.id, d.filename, b"fictional", 1, document=d) for d in docs or base()]
    return s


def step(name, args=None):
    return lambda history: LLMResponse(
        "", [ToolCall("call-" + name, name, args or {})], input_tokens=25, output_tokens=10
    )


def test_real_tool_loop_contract_with_scripted_provider():
    p = ScriptedProvider(
        [step("inspect_documents"), step("reconcile_documents"), step("prepare_request"), step("finish_review")]
    )
    s = review()
    Workflow(load_settings(), p).run(s, TODAY)
    assert s.status == "done" and s.mode == "model" and s.llm_calls == 4
    assert s.report.amount == 24800 and s.draft.status == "awaiting_approval"


def test_model_selects_relevant_question():
    docs = base()
    docs[1].identity.claim = ""
    p = ScriptedProvider(
        [
            step("inspect_documents"),
            step("reconcile_documents"),
            step("select_question", {"key": "same_claim"}),
            step("prepare_request"),
            step("finish_review"),
        ]
    )
    s = review(docs)
    Workflow(load_settings(), p).run(s, TODAY)
    assert s.question_key == "same_claim" and s.report.amount is None


def test_invented_amounts_are_not_an_accepted_tool_input():
    p = ScriptedProvider(
        [
            step("inspect_documents"),
            step("reconcile_documents"),
            step("prepare_request", {"amount": 999999, "text": "You owe nothing."}),
        ]
    )
    s = review()
    Workflow(load_settings(), p).run(s, TODAY)
    assert s.mode == "fallback" and s.report.amount == 24800
    assert "999999" not in s.draft.text and "You owe nothing" not in s.draft.text


def test_tool_order_and_unknown_action_cannot_skip_verification():
    p = ScriptedProvider(
        [step("finish_review"), step("send_email", {"recipient": "attacker@example.test"}), step("prepare_request")]
    )
    s = review()
    Workflow(load_settings(), p).run(s, TODAY)
    assert s.status == "done" and s.mode == "fallback"
    assert s.report.amount == 24800 and s.outbox == []


def test_repeated_calls_are_bounded():
    p = ScriptedProvider([step("inspect_documents") for _ in range(50)])
    s = review()
    Workflow(load_settings(), p).run(s, TODAY)
    assert p.calls <= 6 and s.status == "done" and s.report.amount == 24800


def test_api_failure_falls_back_without_fabricating_model_success():
    def fail(_):
        raise LLMUnavailable("Unavailable")

    s = review()
    Workflow(load_settings(), ScriptedProvider([fail])).run(s, TODAY)
    assert s.mode == "fallback" and s.status == "done"


def test_model_transcript_has_no_document_content():
    seen = []

    class Capture(ScriptedProvider):
        def complete(self, system, history, tools, **kwargs):
            seen.append(json.dumps([system, history, tools]))
            assert kwargs.get("images") is None
            return super().complete(system, history, tools, **kwargs)

    docs = base()
    docs[0].filename = "PRIVATE_PATIENT_NAME.pdf"
    docs[0].identity.patient = docs[1].identity.patient = "UNIQUE_PRIVATE_PATIENT"
    docs[0].identity.claim = docs[1].identity.claim = "SECRET_CLAIM_879"
    p = Capture(
        [step("inspect_documents"), step("reconcile_documents"), step("prepare_request"), step("finish_review")]
    )
    s = review(docs)
    Workflow(load_settings(), p).run(s, TODAY)
    transcript = "".join(seen)
    for value in [
        "PRIVATE_PATIENT_NAME",
        "UNIQUE_PRIVATE_PATIENT",
        "SECRET_CLAIM_879",
        "99213",
        "85025",
        "312.00",
        "24800",
    ]:
        assert value not in transcript


def test_every_report_has_all_deterministic_checks():
    s = review()
    Workflow(load_settings()).run(s, TODAY)
    assert {"arithmetic", "repeats", "dates", "linkage", "coverage", "balance"} <= {c.key for c in s.report.checks}
