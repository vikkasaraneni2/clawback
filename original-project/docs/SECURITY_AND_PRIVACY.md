# Security and privacy boundaries

The relevant attacker controls uploaded content and their own browser requests. The defenses aim to prevent that content from becoming an instruction, another user's data from becoming visible, or an unreviewed draft from becoming an action. They do not establish that the underlying documents are truthful.

| Rubric risk | Implemented control | Evidence and remaining limits |
|---|---|---|
| Wrong output on an edge case | Exact claim linkage, completeness/status gates, integer arithmetic, explicit unknowns | Audit tests and frozen document challenges; one low-resolution case still fails through withholding |
| Missing approval | Server-side exact-payload hash, revision check, expiring HMAC token, single use | Forgery, changed draft, cross-session and replay tests; actual delivery is not implemented |
| Document injection | Rasterized visible input; planner receives typed workflow status only; allowlisted tools and server-authored findings | Visible/hidden instruction sample, transcript privacy test and adversarial scripted tool calls; visible false data can still affect extracted facts |
| Cost / latency blow-up | Byte/page/pixel limits, body receive deadline, concurrent buffer slots, isolated reader timeout, limited workers, model/tool/token guards, no SDK retries | Timeout, body overflow, concurrency and repeat-tool tests; no production load benchmark |
| Privacy leak | Session-scoped lookups, opaque cookie, no uploaded text in model requests, same-origin writes, no-store responses, no external analytics | Cross-session page/export tests and captured provider requests; deployment and host security still matter |

## Data flow

“Local processing” means processing in the application host's Python and OCR processes. It does not mean a hosted version processes files solely inside the user's browser. A model, if enabled, sees document kinds, counts, workflow status and enumerated question keys. It does not receive page images, names, identifiers, service descriptions, codes, amounts, filenames or source text.

Uploads, parsed facts, previews and drafts are kept in session memory. Multipart handling and OCR can use temporary files on the host; their normal cleanup is not a secure-erasure guarantee. Inactive sessions expire after 30 minutes, with a periodic sweep and request-time checks. Deleting a session immediately revokes its routes; a running worker stops at its next boundary and releases its retained data. Downloads are copies outside session control.

Access logs contain request paths and status codes. There is no feature that uploads document contents to telemetry. An operator should not add body logging or error reporting that captures patient records.

## Action boundary

The model has no email, fax, payment, arbitrary HTTP or shell tool. The sandbox outbox records the approved text in the current session. It does not contact anyone. A client cannot bypass the approval checks by skipping the visible button, and a token from another session or revision cannot authorize the current draft.

This gate is useful evidence of the approval design, but it is not a tested production delivery system. A real connector needs destination validation, idempotency and reconciliation after an uncertain network result.

## Web boundary

Untrusted strings are rendered with `textContent` or equivalent text nodes. The policy permits only same-origin scripts and styles, blocks framing, and prevents browser caching of session results. Mutating API calls require a custom request header and reject a conflicting Origin. TLS and secure cookies must be configured for public hosting.

The application supports a single process. Multiple workers without shared session storage will produce missing sessions. The 250 MB retained-data target is an eviction threshold, not a hard process-memory ceiling; requests, decoded images, native libraries and active work also consume memory. OCR workers have a CPU/time limit but are not container-level security sandboxes. Native parser vulnerabilities and host compromise are outside the protections tested here.

## What the tests do not prove

They do not prove resistance to every prompt injection, arbitrary file exploit, privacy attack or denial-of-service pattern. They do establish concrete boundaries for the cases in the test suite. The frozen tests use fictional documents. Live model robustness, independent adversarial testing, real patient-document coverage and production host configuration remain unverified.
