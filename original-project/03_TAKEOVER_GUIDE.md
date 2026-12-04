# Taking over Clawback

Start with the README, run the app, and try the positive, clean and wrong-visit examples. Then read the validation report. You should know what the product does and what remains uncertain before changing it.

## A map of the code

| File | Responsibility | Change here when… |
|---|---|---|
| `clawback/domain.py` | Public document facts, answers, findings and report contracts | A field or output meaning changes |
| `clawback/ingest.py` | File checks, visible-page rendering, OCR, source coordinates | A supported document cannot be read |
| `clawback/extract/parser.py` | Token and column interpretation | A date, quantity, code or EOB column is parsed incorrectly |
| `clawback/reader.py` | Document assembly, explicit summaries, completeness and ambiguity | A page count, summary or description-only service needs handling |
| `clawback/identity.py` | Identity gates, service groups and exact reversals | Records are linked too loosely or conservatively |
| `clawback/audit.py` | Checks, questions, reconciliation and draft content | The business logic or next action is wrong |
| `clawback/workflow.py` | Tool order, worker isolation, budgets and fallback | Model orchestration, cancellation or time bounds change |
| `clawback/llm.py` | OpenAI / Anthropic SDK adapters | A provider's interface changes |
| `clawback/security.py` | Approval tokens and rate limits | Approval semantics or abuse controls change |
| `clawback/web/app.py` | HTTP routes, sessions, edits, exports and admission limits | A web workflow or privacy boundary fails |
| `clawback/packet.py` | PDF and JSON review exports | The portable record needs changes |
| `clawback/web/static/` | Interface, interaction and styling | The product needs a usability change |
| `scripts/` | Setup checks, fixtures, evaluation, export and optional live validation | Reproducing or extending evidence |

`models.py` contains internal OCR parser contracts. `domain.py` is the application contract. A parser object must pass through `reader.py` before becoming an application fact.

## Reproduce the recorded state

Install `requirements-dev.txt`; run `python -m pytest -q`. Run the frozen PDF challenge set into a **new** output filename. The first and post-fix outputs in `validation/` are historical records; do not overwrite them. The evaluation date is fixed at 2026-12-03 so future-date and statement-date checks remain reproducible. The live app uses the current date.

`python scripts/export_example.py` exercises actual worker isolation and OCR, then regenerates the fictional PDF and JSON review packet. `python scripts/doctor.py` reports installed prerequisites without displaying credentials.

## How to change a rule safely

1. Save the smallest fictional input that reproduces the problem and state the expected result independently of the implementation.
2. Identify the layer at fault. OCR errors, record-linking errors and arithmetic errors need different fixes.
3. Add a regression test that fails before the fix. Include a neighboring case that must remain valid when the rule's boundary changes.
4. Make the smallest relevant change. Do not weaken identity, completeness or approval gates just to make an example succeed.
5. Run the affected tests, then the full suite if the contract or shared behavior changed. Re-run document evaluation when the reader, matcher or audit logic changes.
6. Update `redteam/03_FIX_LOG.md`, measured results and user-facing scope. A changed claim needs changed documentation.

## Invariants worth preserving

Money is integer cents. Unknown is distinct from zero. The headline comes from one reconciliation, not a sum of flags. A repeated service is not automatically an error. A missing identifier is not the same as a conflicting identifier. Every changed fact or answer invalidates the prior draft approval. A model response cannot create a finding or authorize the outbox action. Documents from different sessions must never be visible through identifiers guessed in a URL.

The local workflow must stay operational without model access. If a provider fails, the interface must identify the fallback. If the reader cannot finish, the app must show a failure rather than a partly computed amount.

## Current improvement priorities

| Priority | Work | Acceptance evidence |
|---|---|---|
| 1 | Configure and validate a real model | Recorded tool calls, exact results, fallback rate, tokens and latency using `check_live_model.py --live` |
| 1 | Independently assemble roughly ten additional cases | Labels fixed before running; positive, clean and withholding cases; first run retained |
| 2 | Improve low-resolution scan handling | Recover challenge 09 without weakening the wrong-code and missing-page gates; new scans test generalization |
| 2 | Broaden table layouts and multilingual names | Provenance retained; no silent column swaps; a separate unseen set after each material parser change |
| 3 | Measure practical value with users | Completion time and correct next action against the same manual task; no invented time-saved claims |
| 3 | Extend document types | Separate eligibility and linkage rules, additional evidence and scope; do not reuse the headline indiscriminately |

The low-resolution scan currently requires a clearer source. Codes and identity fields are not freely editable in the browser. Adding reviewed corrections for them would require explicit provenance, careful invalidation and new conflict tests; fuzzy automatic matching is not a substitute.

## Things to keep out of the package

No API keys, session dumps from real users, unredacted patient documents, private team conversations, or unverified performance claims. Synthetic development cases are labeled as such. Avoid describing tests as independent once they have informed development.

## If the specification changes

Read `docs/SPEC_TRACEABILITY.md` first. Update the supported input/output contract, then tests and implementation, then the README and validation report. For external actions, a real connector also needs idempotency, destination validation, failure reconciliation and a fresh approval of the exact action. The existing outbox is intentionally a sandbox, and its success is not evidence that real delivery works.
