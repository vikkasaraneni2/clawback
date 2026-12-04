"""Real SDK serialization against a mock HTTP transport; no live model calls."""

import json
import httpx2 as httpx
import pytest
from clawback.llm import OpenAIProvider, AnthropicProvider, LLMUnavailable
from clawback.workflow import TOOLS

HISTORY = [
    {"role": "user", "text": "Review the uploaded documents."},
    {"role": "assistant", "text": "", "tool_calls": [{"id": "call1", "name": "inspect_documents", "args": {}}]},
    {
        "role": "tool_results",
        "results": [{"id": "call1", "name": "inspect_documents", "content": '{"document_count":2}'}],
    },
]


def test_openai_sdk_contract():
    captured = []

    def respond(request):
        captured.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "test-response",
                "object": "chat.completion",
                "created": 0,
                "model": "test-model",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": "tool_calls",
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call2",
                                    "type": "function",
                                    "function": {"name": "reconcile_documents", "arguments": "{}"},
                                }
                            ],
                        },
                    }
                ],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
            },
        )

    provider = OpenAIProvider(
        "test-key", "test-model", 2, http_client=httpx.Client(transport=httpx.MockTransport(respond), trust_env=False)
    )
    result = provider.complete("Use tools.", HISTORY, TOOLS, max_tokens=500)
    provider._client.close()
    assert result.tool_calls[0].name == "reconcile_documents"
    assert (result.input_tokens, result.output_tokens) == (100, 20)
    assert captured[0]["max_completion_tokens"] == 500
    assert captured[0]["messages"][-1]["tool_call_id"] == "call1"
    assert captured[0]["tools"][0]["function"]["name"] == "inspect_documents"


def test_anthropic_sdk_contract():
    captured = []

    def respond(request):
        captured.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "msg_test",
                "type": "message",
                "role": "assistant",
                "model": "test-model",
                "content": [{"type": "tool_use", "id": "call2", "name": "reconcile_documents", "input": {}}],
                "stop_reason": "tool_use",
                "stop_sequence": None,
                "usage": {"input_tokens": 100, "output_tokens": 20},
            },
        )

    provider = AnthropicProvider(
        "test-key", "test-model", 2, http_client=httpx.Client(transport=httpx.MockTransport(respond), trust_env=False)
    )
    result = provider.complete("Use tools.", HISTORY, TOOLS, max_tokens=500)
    provider._client.close()
    assert result.tool_calls[0].name == "reconcile_documents"
    assert captured[0]["max_tokens"] == 500
    assert captured[0]["messages"][-1]["content"][0]["tool_use_id"] == "call1"
    assert captured[0]["tools"][0]["input_schema"]["additionalProperties"] is False


@pytest.mark.parametrize("kind", ["openai", "anthropic"])
def test_api_failure_does_not_retry(kind):
    calls = []

    def respond(request):
        calls.append(1)
        return httpx.Response(500, json={"error": {"type": "api_error", "message": "Test error"}})

    client = httpx.Client(transport=httpx.MockTransport(respond), trust_env=False)
    if kind == "openai":
        p = OpenAIProvider("test-key", "test-model", 2, http_client=client)
    else:
        p = AnthropicProvider("test-key", "test-model", 2, http_client=client)
    with pytest.raises(LLMUnavailable):
        p.complete("Use tools.", HISTORY, TOOLS)
    p._client.close()
    assert len(calls) == 1
