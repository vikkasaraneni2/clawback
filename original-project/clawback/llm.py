"""Thin, provider-neutral LLM interface with tool calling.

Internal history format (provider-agnostic):
    {"role": "user", "text": str}
    {"role": "assistant", "text": str, "tool_calls": [{"id", "name", "args"}]}
    {"role": "tool_results", "results": [{"id", "name", "content": str, "is_error": bool}]}

Converters map this onto Anthropic Messages and OpenAI Chat Completions, so the
agent loop is written once and the provider is a deployment choice.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from clawback.config import Settings


class LLMUnavailable(Exception):
    """The model could not be reached or returned something unusable."""


@dataclass
class ToolCall:
    id: str
    name: str
    args: dict[str, Any]


@dataclass
class LLMResponse:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


class Provider:
    name = "base"
    model = ""

    def complete(
        self,
        system: str,
        history: list[dict],
        tools: list[dict],
        tool_choice: str | None = None,
        max_tokens: int = 2000,
    ) -> LLMResponse:
        raise NotImplementedError


class AnthropicProvider(Provider):
    name = "anthropic"

    def __init__(self, api_key: str, model: str, timeout: int, http_client=None):
        import anthropic

        self._client = anthropic.Anthropic(
            api_key=api_key,
            timeout=timeout,
            max_retries=0,
            **({"http_client": http_client} if http_client is not None else {}),
        )
        if not model:
            raise ValueError("Set CLAWBACK_AGENT_MODEL to a model available in your account.")
        self.model = model

    @staticmethod
    def _convert(history: list[dict]) -> list[dict]:
        msgs: list[dict] = []
        for turn in history:
            if turn["role"] == "user":
                content = [{"type": "text", "text": turn["text"]}]
                msgs.append({"role": "user", "content": content})
            elif turn["role"] == "assistant":
                content = []
                if turn.get("text"):
                    content.append({"type": "text", "text": turn["text"]})
                for tc in turn.get("tool_calls", []):
                    content.append({"type": "tool_use", "id": tc["id"], "name": tc["name"], "input": tc["args"]})
                msgs.append({"role": "assistant", "content": content or [{"type": "text", "text": "."}]})
            elif turn["role"] == "tool_results":
                msgs.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": r["id"],
                                "content": r["content"],
                                "is_error": bool(r.get("is_error")),
                            }
                            for r in turn["results"]
                        ],
                    }
                )
        return msgs

    def complete(self, system, history, tools, tool_choice=None, max_tokens=2000):
        import anthropic

        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": self._convert(history),
        }
        if tools:
            kwargs["tools"] = [
                {"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in tools
            ]
            if tool_choice:
                kwargs["tool_choice"] = {"type": "tool", "name": tool_choice}
        try:
            resp = self._client.messages.create(**kwargs)
        except anthropic.APIError as exc:
            raise LLMUnavailable(f"Anthropic API error: {type(exc).__name__}") from exc
        text = "".join(b.text for b in resp.content if b.type == "text")
        calls = [ToolCall(b.id, b.name, dict(b.input)) for b in resp.content if b.type == "tool_use"]
        return LLMResponse(text, calls, resp.usage.input_tokens, resp.usage.output_tokens)


class OpenAIProvider(Provider):
    name = "openai"

    def __init__(self, api_key: str, model: str, timeout: int, http_client=None):
        import openai

        if not model:
            raise ValueError("Set OPENAI_MODEL (or CLAWBACK_AGENT_MODEL) when using the OpenAI provider.")
        self._client = openai.OpenAI(
            api_key=api_key,
            timeout=timeout,
            max_retries=0,
            **({"http_client": http_client} if http_client is not None else {}),
        )
        self.model = model

    @staticmethod
    def _convert(system: str, history: list[dict]) -> list[dict]:
        msgs: list[dict] = [{"role": "system", "content": system}]
        for turn in history:
            if turn["role"] == "user":
                msgs.append({"role": "user", "content": turn["text"]})
            elif turn["role"] == "assistant":
                m: dict[str, Any] = {"role": "assistant", "content": turn.get("text") or None}
                if turn.get("tool_calls"):
                    m["tool_calls"] = [
                        {
                            "id": tc["id"],
                            "type": "function",
                            "function": {"name": tc["name"], "arguments": json.dumps(tc["args"])},
                        }
                        for tc in turn["tool_calls"]
                    ]
                msgs.append(m)
            elif turn["role"] == "tool_results":
                for r in turn["results"]:
                    msgs.append({"role": "tool", "tool_call_id": r["id"], "content": r["content"]})
        return msgs

    def complete(self, system, history, tools, tool_choice=None, max_tokens=2000):
        import openai

        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": self._convert(system, history),
            "max_completion_tokens": max_tokens,
        }
        if tools:
            kwargs["tools"] = [{"type": "function", "function": t} for t in tools]
            if tool_choice:
                kwargs["tool_choice"] = {"type": "function", "function": {"name": tool_choice}}
        try:
            resp = self._client.chat.completions.create(**kwargs)
        except openai.OpenAIError as exc:
            raise LLMUnavailable(f"OpenAI API error: {type(exc).__name__}") from exc
        msg = resp.choices[0].message
        calls = []
        for tc in msg.tool_calls or []:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {"_unparseable": True}
            calls.append(ToolCall(tc.id, tc.function.name, args))
        usage = resp.usage
        return LLMResponse(
            msg.content or "", calls, getattr(usage, "prompt_tokens", 0), getattr(usage, "completion_tokens", 0)
        )


class ScriptedProvider(Provider):
    """Deterministic provider for tests and adversarial evals.

    `script` is a list of callables taking the history and returning an LLMResponse.
    """

    name = "scripted"
    model = "scripted"

    def __init__(self, script: list[Callable[[list[dict]], LLMResponse]]):
        self.script = list(script)
        self.calls = 0

    def complete(self, system, history, tools, tool_choice=None, max_tokens=2000):
        if self.calls >= len(self.script):
            return LLMResponse("Done.")
        fn = self.script[self.calls]
        self.calls += 1
        return fn(history)


def make_provider(settings: Settings, model: str | None = None) -> Provider | None:
    model = model or settings.agent_model
    if settings.llm_provider == "anthropic" and settings.anthropic_api_key:
        return AnthropicProvider(settings.anthropic_api_key, model, settings.llm_timeout_s)
    if settings.llm_provider == "openai" and settings.openai_api_key:
        return OpenAIProvider(settings.openai_api_key, model, settings.llm_timeout_s)
    return None
