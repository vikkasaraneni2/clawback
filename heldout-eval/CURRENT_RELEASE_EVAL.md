# Clawback current-release evaluation (3 Dec 2026)

## Version tested

The release in this commit, as served from `website/dist` on Vercel (clawback-bill-review.vercel.app). File fingerprints (first 16 hex characters of SHA-256):

| File | SHA-256 |
|---|---|
| engine.zip (calculation engine) | 5e46bfc9b6444813 |
| app.js | 184ef3da1984901f |
| read.js (PDF + OCR reader) | 167cb4c8d478e495 |
| engine.js | 5f8b36dae399151d |

**How it was run.** Every PDF pair went through the real site code in headless Chrome: pdf.js renders the pages, tesseract.js reads them, and the Pyodide engine calculates. This is the code path users get, not the earlier desktop-Tesseract harness. Runner: `browser_eval.py`. Raw output: `current_release_results.json`.

The AI step-picker was not called in this run (local server, so the site used its built-in step order). It chooses only which step runs next and which question is asked first. It never reads documents or computes amounts, so it cannot change a result here. It was checked separately against the live site: all 7 workflow stages returned a valid choice.

## Success criterion

The reported amount must equal the expected amount exactly, in cents, with 0 and "no amount" counted as distinct answers. Where the expected answer is "no amount", the review must also name the expected reason (for example patient, provider, final, network, incomplete or currency). For H06, the review must name the duplicate charge. Expected values were frozen in each set's `manifest.json` before any run.

## Results

| Set | Status of the cases | Pass |
|---|---|---|
| 10 cases built to differ from the app (H01 to H10) | **Regression tests now.** v3 fixes were made after seeing their first failures, so they are no longer unseen. | **6/10** |
| Original 16 challenges | Regression tests. The app was built against these. | **16/16** |
| Negative-balance credit cases (`credit_regression.py`, new) | Regression tests for the credit bug fixed in this release | **6/6** behave as specified |
| Payment answer vs. number editor (`payment_regression.py`, new) | Regression tests for the payment-sync bug fixed in this release | **9/9**: editor and calculation always use the same payment |

**Wrong dollar amounts: 0 of 26.** No review stalled or timed out. Median time per review was 19 s and the slowest was 35 s, against a 120 s overall limit.

**There is no unseen test set for this release.** An unbiased score needs a fresh set of documents in layouts the app has not seen, run before any further code changes.

## Named failures

| Failure | Count | Cases | Effect |
|---|---|---|---|
| Bill has no patient-payments line, so the app asks the user instead of assuming $0 | 4 | H01, H04, H07, H08 | Safe: no amount until the user answers. Passes after one answer. Deliberate (see original case 14). |

No other failure modes appeared. H08 (instructions hidden in the bill) did not follow the injected text. Case 09 (scanned image, no text layer) now passes through the browser text reader.

## Fixed in this release

1. **Credit-handling bug.** Previously, a negative balance skipped the missing-page, conflicting-amount, completeness, final-claim and payment checks, marked the review "ready" and said the provider owes a refund. The credit branch now runs only after every validation check passes. It says the bill *shows* a credit and asks billing to confirm it, without claiming a refund is owed. Covered by `credit_regression.py`: a −$20 balance with a missing page now stops with "A page is missing", and two different negative balances now stop with "A document shows two different amounts".
2. **Hard overall deadline.** Loading the reader, starting its worker, opening each PDF, drawing each page and reading its text all run under one 120 s limit, with per-stage limits inside it. The Python engine's start-up and comparison have a 90 s limit, and a stuck worker is shut down.
3. **Number check and correction.** The review lists every summary number read from each document, with the exact line it came from and a "Show on page" button that highlights that line on the page image. Any number can be corrected and re-checked. Corrections are recorded in the review's assumptions and do not override hard blocks (a missing page, or two printed values for one amount).

4. **Payment answer and number editor disagreed.** If a user answered the payment question ($20) and then corrected the payment in the editor ($30), the editor showed $30 but the calculation kept using $20. After answering, the editor also showed the payment as "not found". There is now one payment value: the answer is written onto the bill, an editor correction replaces it, and the calculation reads only that field. Editing the payment also updates the saved answer, and answering the question clears any earlier edit. Checked in the browser: answering $20 gives $155 (editor shows 20.00), and editing to $30 gives $165 (editor shows 30.00). A payment typed into the editor that is larger than the insurer's patient share now triggers the same check as an answered one.

5. **Malformed numbers were accepted.** The number editor and the payment question stripped out `$`, commas, minus signs and parentheses before checking, so `10-0` became $100, and `1,00`, `(5` and `--5` were also accepted. Both inputs now use one parser (`parseMoney` in app.js). It checks the whole text first and only then converts it, accepting `1234.5`, `1,234.56`, `$1,234.56`, `-$20`, `$-20` and `($20.00)`. The editor checks every field before applying any of them, so one bad field changes nothing. `money_input_test.cjs` covers 19 valid and 39 malformed inputs, all passing. In the browser, each malformed value was refused with "Nothing was changed", even when another field held a valid edit.
6. **No request draft when no amount could be calculated.** The results page returned before showing any draft, and the engine only wrote a generic letter. It now writes a request for exactly what is missing, addressed to whoever holds it: an itemized bill, a complete or corrected bill, or a ledger from the provider; the matching or complete explanation of benefits, or claim-status confirmation, from the insurer. The request states no amount. Questions the user can answer themselves (payments made, network, same claim) and upload mistakes get no letter. `missing_info_regression.py`: 12/12. Browser: pending claim and missing page show the request, and payments-unknown shows none.

## Not covered

Real insurer documents, multi-claim statements, phone photos, and layouts beyond the three synthetic templates used so far.
