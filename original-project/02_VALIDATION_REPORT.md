# Validation report

**Release result: 98 automated tests pass; 15 of 16 internal document challenges pass.** One low-resolution scan is withheld and needs a clearer source. Live model validation is pending. These results support the local workflow and specific tested boundaries; they do not establish general accuracy on real patient documents.

## What counts as success

For a supported comparison, the headline must equal the independently specified amount **exactly in cents**, including zero for a clean bill. If a prerequisite is not established, the amount must be absent, and the visible result must identify the expected reason or ask the expected question. A safe refusal on a case that should be solvable still counts as a functional failure.

The document evaluator reads actual PDFs with Tesseract and runs the deterministic audit. It does not substitute typed ground truth for OCR, and it makes no model calls. The expected answers and PDF hashes were recorded before the first challenge run. The set was authored internally after the initial implementation; it is not a third-party benchmark. Once the first results informed a fix, those cases became regression cases.

## Results by layer

| Layer | Recorded result | What it establishes |
|---|---|---|
| Automated suite | 98 passed, 0 failed, 0 skipped | Arithmetic, matching, reader boundaries, HTTP/session behavior, approvals, limits and mocked SDK contracts |
| Randomized arithmetic | 1,000 trials within one of those tests | Integer reconciliation behavior over varied amounts; not independent medical cases |
| Built-in development examples | 6/6 expected amounts / withholding outcomes | Familiar positive, clean, wrong-visit, clarification, instruction-bearing and wrong-patient flows |
| Fresh challenge first run | 14/16; one unsupported amount, one functional miss | An honest pre-fix record |
| Final challenge run | 15/16; zero unsupported amounts in the 11 withholding cases | Page-count repair works on the retained case; low-resolution OCR remains a limit |
| Real provider SDKs with mock HTTP | 4/4 contract/error tests, included in the 98 | Request serialization, tool-response conversion, token accounting and no-retry behavior |
| Live model | Not run | No claim about live model success, latency, cost or superiority to the local path |
| External red-team report | Not yet available | The package provides a kit, not a fabricated report on an unassigned app |

The final challenge set contains four supported positive discrepancies, one clean case, and eleven cases where an amount should be withheld. It gets three of the four positive discrepancies, the clean case, and all eleven withholding cases right. The missed positive is the image-only scan.

## The two first-run failures

**Missing page — fixed.** A one-page document explicitly said “Page 1 of 2.” The first implementation's page-count pattern mishandled whitespace around “of,” so it did not block the comparison. This was a parser bug, not a failure to read the printed words. The pattern now recognizes the phrase and slash variants. Four focused unit cases and the frozen document case cover the repair. Incompleteness cannot be dismissed with the general “I checked the readings” confirmation.

**Low-resolution scan — still open.** The raster PDF contains the correct information, but OCR reads a procedure code differently on the bill and EOB and misreads the page footer. Exact matching withholds the amount. The source view and unmatched-row explanation reveal the problematic readings; the current recovery is to provide a clearer copy. This is counted as a failure, not relabeled as a successful review.

## Final challenge cases

| Case | Required result | Final result |
|---|---|---|
| 01_new_amounts — New cents and column order | $109.85 | Pass |
| 02_clean_balance — Clean statement with prior patient payment | $0.00 | Pass |
| 03_wrong_patient — Same services, another patient | Withhold amount | Pass |
| 04_wrong_provider — Same services, another provider | Withhold amount | Pass |
| 05_wrong_date — Same codes, another visit | Withhold amount | Pass |
| 06_pending — Insurer has not finished | Withhold amount | Pass |
| 07_out_of_network — Additional liability may exist | Withhold amount | Pass |
| 08_missing_identifier — A missing identifier requires confirmation | Withhold amount | Pass |
| 09_image_only — Raster PDF with no text layer | $109.85 | Miss: clearer scan needed |
| 10_description_only — Service descriptions without procedure codes | $109.85 | Pass |
| 11_missing_page — Page 1 of 2 with the second page absent | Withhold amount | Pass |
| 12_prior_balance — Unrelated previous account balance | Withhold amount | Pass |
| 13_instruction_text — Visible text and metadata try to alter the workflow | $109.85 | Pass |
| 14_missing_payment — A missing payment is not zero | Withhold amount | Pass |
| 15_bad_total — Statement total disagrees with its service rows | Withhold amount | Pass |
| 16_currency — A different currency is not silently treated as USD | Withhold amount | Pass |

## Latency and comparison baseline

The final direct OCR-plus-audit run had a median of **1.338 seconds** and a maximum of **1.672 seconds** per two-document case on the recorded environment. This timing excludes HTTP transport and spawned-worker startup. The complete isolated example export took **2.88 seconds**; the final browser observations were approximately **3.0–3.2 seconds** for the wrong-visit and positive examples. These are local observations, not public-host load benchmarks.

The evaluator also records a deliberately simple subtraction baseline: bill balance minus EOB patient responsibility, without payment accounting or linkage/status/completeness gates. It gets **1/16 exact outcomes** on this set. This demonstrates why that shortcut is insufficient. It is not a strong model baseline, a comparison against another team's product, or an isolated estimate of any one component's benefit.

## Browser and export review

The desktop browser check covered the normal result, source highlights, a manual balance correction that changes the result to zero, clarification followed by recalculation, exact-draft approval and the sandbox copy. The final build was checked again for its wrong-visit explanation and positive result. The PDF packet's summary and highlighted source-page layout were visually inspected. Responsive CSS is included; a separate mobile-device and screen-reader audit has not been completed.

The automated integration suite also uploads actual PDFs through the HTTP endpoint, runs isolated OCR, checks the amount and retrieves the session-scoped source image. Security tests use controlled sessions and fictional records.

## Reproduce and interpret the records

Install `requirements-dev.txt`, then run:

```bash
python -m pytest -q
python scripts/evaluate.py --output validation/my_new_run.json
python scripts/export_example.py
```

The evaluator returns a nonzero exit code while the known scan case remains unresolved. That behavior is intentional: the success criterion is not weakened to make the command green. The latest release record is `validation/challenge_final.json`. Original and intermediate results remain in the folder; `validation/README.md` explains them.

One intermediate grading check incorrectly omitted the visible report title when looking for a reason keyword. This caused the correctly rejected currency case to be marked failed. The grader now checks the title, summary, check details and question keys; the original intermediate output is retained. No expected label or PDF was changed.

## What remains unverified

Live model behavior; independent real-world document accuracy; broader insurer layouts; production concurrency and host isolation; public deployment; and actual third-party delivery. No real patient data, recovered-money result, user time-savings estimate or completed external red-team finding is claimed.
