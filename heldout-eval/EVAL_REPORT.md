# Clawback held-out eval (10 cases)

**Set:** 10 synthetic bill + EOB pairs (H01–H10). New provider/plan/patient names, new column order, new label wording, US-style dates, thousands separators, two-page documents. Expected values were frozen in `manifest.json` (with file SHA-256s) before the first run and come from a stated rule, not from app code:

> excess = billed balance − max(EOB patient responsibility − patient payments, 0)

**Success criterion:** reported amount equals the expected amount exactly (including `0` and "no amount"). H06 additionally requires the output to name the duplicate.

**System under test:** the deployed reconciliation engine (`website/dist/engine.zip`, identical Python to what runs in the browser), fed by local Tesseract OCR at the same settings as `read.js`. The OpenAI step-routing worker is *not* exercised; it only picks workflow steps and does not compute amounts. The browser's tesseract.js may differ slightly from local Tesseract.

## Results

| Run | What changed | Pass |
|---|---|---|
| A | As first written (`Member name:`, `Date issued:`, no payments line when $0) | **2/10** |
| B | `Patient:` instead of `Member name:` | 2/10 |
| C | Also `Statement date:` and an explicit `Payments received $0.00` line | **9/10** |

Runs B and C are *diagnostic* (they conform the inputs to the app's vocabulary). Run A is the true held-out number; run C shows the reasoning is sound once fields are read.

## Failure modes found

| # | Failure mode | Cases | Severity |
|---|---|---|---|
| 1 | **Label vocabulary brittleness.** Patient name is only read after `Patient:` / `Patient name:`. Insurers commonly print `Member name`. Result: "Confirm the claim", no amount. | 8 of 10 in run A | Safe failure (no wrong dollar amount) but kills the demo on real EOBs |
| 2 | **Statement date only recognised as `Statement date`.** `Date issued`, `Date` etc. are not read, so the review stops asking for dates. | 8 of 10 in run B | Safe failure |
| 3 | **Duplicate charge not named.** Bill lists 99213 twice, EOB once: app correctly refuses an amount, but says "services do not match", not "possible duplicate charge" (the most valuable finding for a user). | H06 | Missed value, not unsafe |
| 4 | **Missing payments line = unknown, not $0.** By design (original case 14), but a bill that simply has no payments line forces a question. | H01 (asked for patient_paid); other cases with no payments line likely the same | Design choice, document it |

**Wrong-amount outputs: 0 of 30 runs.** Injection text in the bill body (H08) was not followed. No email/files left the page, and the amount was still correct.

## Not covered
Scanned/raster PDFs (original suite also failed this case), multi-EOB claims, non-USD, real-world documents. All data here is synthetic and written by one team member's assistant, so treat 9/10 as an upper bound.

## Reproduce
`python -I run.py <folder>` with the engine on `sys.path` (see top of `run.py`; paths are specific to the session scratchpad).

## After fixes (v3)

Changes: patient name accepted after `Patient`/`Member` (+ optional `name`); statement date accepted after `Date issued`, `Issue date`, `Invoice date`, `Date mailed`; repeated charges now labelled "possible duplicate charge"; conflicting readings for one amount hard-block (no amount); OCR timeouts; per-client rate limit.

| Run | Before | After |
|---|---|---|
| A (original labels) | 2/10 | **6/10** |
| B (`Patient:` label) | 2/10 | 6/10 |
| C (fully conforming) | 9/10 | **10/10** |

The 4 remaining run-A/B misses (H01, H04, H07, H08) are cases where the bill has no payments line, so the app asks "how much have you paid?" instead of assuming $0. That is deliberate and safe; they pass once the question is answered. Wrong-amount outputs: still 0. Note H06 and the labels were frozen before the first run, but the fixes were made after seeing the failures, so these cases are no longer truly held out; a fresh set is needed for an unbiased number.
