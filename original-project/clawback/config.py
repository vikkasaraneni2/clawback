"""Runtime configuration, read once from environment variables.

Every limit that protects the app (cost, latency, abuse) lives here so it can be
tuned on demo day without code changes.
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE_DIR = Path(__file__).resolve().parent


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    return int(raw) if raw not in (None, "") else default


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw in (None, ""):
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    samples_dir: Path
    llm_provider: str  # "anthropic", "openai" or "none"
    anthropic_api_key: str | None
    openai_api_key: str | None
    agent_model: str
    secret_key: bytes
    trust_proxy: bool
    secure_cookies: bool
    # Abuse, cost and latency limits.
    max_upload_bytes: int = 10 * 1024 * 1024
    max_files: int = 4
    max_pages: int = 6
    max_image_pixels: int = 40_000_000
    render_dpi: int = 200
    session_ttl_s: int = 1800
    max_sessions: int = 100
    max_concurrent_runs: int = 3
    max_runs_per_session: int = 8
    max_tool_calls: int = 16
    max_llm_calls: int = 6
    max_run_seconds: int = 180
    llm_timeout_s: int = 20
    document_timeout_s: int = 40


def load_settings() -> Settings:
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY") or None
    openai_key = os.environ.get("OPENAI_API_KEY") or None
    provider = os.environ.get("CLAWBACK_LLM_PROVIDER", "").strip().lower()
    if not provider:
        provider = "anthropic" if anthropic_key else "openai" if openai_key else "none"
    default_model = os.environ.get("ANTHROPIC_MODEL" if provider == "anthropic" else "OPENAI_MODEL", "")
    secret = os.environ.get("CLAWBACK_SECRET")
    return Settings(
        samples_dir=Path(os.environ.get("CLAWBACK_SAMPLES", ROOT / "samples")),
        llm_provider=provider,
        anthropic_api_key=anthropic_key,
        openai_api_key=openai_key,
        agent_model=os.environ.get("CLAWBACK_AGENT_MODEL", default_model),
        secret_key=(secret.encode() if secret else secrets.token_bytes(32)),
        trust_proxy=_bool("CLAWBACK_TRUST_PROXY", False),
        secure_cookies=_bool("CLAWBACK_SECURE_COOKIES", False),
        max_upload_bytes=_int("CLAWBACK_MAX_UPLOAD_BYTES", 10 * 1024 * 1024),
        max_files=_int("CLAWBACK_MAX_FILES", 4),
        max_pages=_int("CLAWBACK_MAX_PAGES", 6),
        max_concurrent_runs=_int("CLAWBACK_MAX_CONCURRENT_RUNS", 3),
        max_runs_per_session=_int("CLAWBACK_MAX_RUNS_PER_SESSION", 8),
        max_tool_calls=_int("CLAWBACK_MAX_TOOL_CALLS", 16),
        max_llm_calls=_int("CLAWBACK_MAX_LLM_CALLS", 6),
        max_run_seconds=_int("CLAWBACK_MAX_RUN_SECONDS", 180),
    )
