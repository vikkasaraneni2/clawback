# Setup and operation

## Prerequisites

Python 3.11+, Tesseract with English language data, and the packages pinned in `requirements.txt`. Python 3.12.16 and Tesseract 5.5.0 were used for the recorded run; `validation/environment.json` is the machine-readable record. The frontend needs no npm installation or build step.

Install `requirements-dev.txt` for tests and both provider SDKs. Start with `python -m clawback.web.app`. The default host is `127.0.0.1`, port `8000`. `--host` and `--port` override those defaults. `python scripts/doctor.py` checks prerequisites without provider requests or secret output.

The included `package.json` is a convenience for a preview runner. It is not needed to use the Python application. The Dockerfile is supplied for portability but was not built or deployed in this environment.

## Local and model-guided modes

With no key, document reading, matching, checks, questions, corrections, drafts and exports all work locally. The interface states that no model was used.

To enable a model later, install `requirements-model.txt`. Set environment variables in your shell or a secret manager:

| Provider | Required variables |
|---|---|
| OpenAI | `CLAWBACK_LLM_PROVIDER=openai`, `OPENAI_API_KEY`, `OPENAI_MODEL` |
| Anthropic | `CLAWBACK_LLM_PROVIDER=anthropic`, `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` |

Choose a tool-capable model available in the account. `CLAWBACK_AGENT_MODEL` overrides the provider-specific model variable. No model name is guessed. The app does not load `.env` automatically, and keys should not be written into the package.

Without `--live`, `python scripts/check_live_model.py` reports pending and makes no calls. After setting a key, the following command makes billable requests:

```bash
python scripts/check_live_model.py --live --output validation/live_first_run.json
```

Success requires a completed model-guided tool loop and the expected result; a local fallback does not count as a live pass. The script runs development examples, not a new held-out set. Review tokens, latency, fallback frequency, tool order and question selection. Record the model/version used and perform independent cases before making broad performance claims.

## Default resource limits

| Resource | Default |
|---|---:|
| Files per review | 4 |
| Bytes per file | 10 MiB |
| Pages per document / review | 6 / 12 |
| Image pixel count | 40 million |
| Parsed service rows per document | 150 |
| Concurrent request-body buffers | 6 |
| Total request-body receiving time | 30 seconds |
| Concurrent review workers | 3 |
| Reviews per session | 8 |
| Inactive session lifetime | 30 minutes |
| Maximum sessions | 100, subject to eviction |
| Retained upload/preview eviction target | 250 MB |
| Reader process timeout | 40 seconds per document |
| Tesseract call timeout | 12 seconds |
| Workflow deadline | 180 seconds, checked at tool boundaries |
| Model requests / tool invocations per run | 6 / 16 |
| Tools accepted from one response | 4 |
| Requested model output tokens per call | 500 |
| Observed total-token stopping guard | 18,000 |
| Provider timeout / SDK retries | 20 seconds / 0 |
| Approval token lifetime | 10 minutes |

The token guard is checked after a response; it is not an exact dollar-spend cap. Provider prices and reasoning-token behavior differ. The workflow avoids starting a provider call when less than its configured timeout remains; native and process cleanup can add a little time. Public hosting also needs appropriate memory, request and ingress limits.

## Troubleshooting

**Tesseract not found:** install it and confirm `tesseract --version` works in the same shell. A working Python import is not sufficient.

**A document is withheld:** inspect the highlighted rows and extracted numbers. Wrong identity or different services may be correct refusals. Request a complete or clearer copy when a code or printed page count is unreadable. Do not change the expected result merely to make a test pass.

**A session disappears:** sessions are temporary and held in one process. A restart, expiry, eviction or multiple app workers can explain it.

**A model does not run:** verify provider choice, SDK installation, key presence and model availability without printing the key. Provider failures must leave the mode labeled as local/fallback. A proxy requiring additional transport support can also prevent client startup.

**Browser requests fail behind a proxy:** use one canonical HTTPS origin, preserve the intended host and forward the scheme correctly. Enable `CLAWBACK_SECURE_COOKIES=true` for HTTPS. Set `CLAWBACK_TRUST_PROXY=true` only behind an ingress that controls forwarded client headers; do not blindly trust client-supplied values. Test two independent sessions at the actual public URL.

## A future deployment check

Deployment is not part of the validated deliverable. Before enabling a public URL: use one worker, a non-root host/container, HTTPS, secret-manager credentials, appropriate limits and controlled proxy headers. Verify uploads, sessions, source images, exports, delete/expiry, a clean case, a wrong-visit case and a real model run at that URL. Use fictional examples for open testing.
