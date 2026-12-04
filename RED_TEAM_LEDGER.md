# Red-team ledger, Clawback v7 (4 Dec 2026)

Evidence key: F = 18 handoff fixtures run through the same engine as the browser (local Tesseract, first attempt); B = browser upload path (browser OCR); L = our own layout/planted-error variants; R = regression suites (16-case challenge set 16/16; held-out 10/10 standard labels, 6/10 as first written; edge battery unchanged). Build: v8. Not deployed anywhere.

| ID | Finding | Status | What changed | Evidence | Still open |
|---|---|---|---|---|---|
| RT01 | EOB amounts not read on unfamiliar layouts | Partly fixed | More label wording (total billed, patient/member/your responsibility, amount you may owe, paid by plan, plan discount, patient owes); header chosen by what fits the rows; wrapped headings accepted when columns are confirmed by arithmetic and the printed totals | F 18/18 as specified; B: multiline, surname-first, denied; L 5 layouts | Label-above-value with no service rows is not read (blocked with a precise message); no spatial label/value association |
| RT02 | Reading failure shown as a mismatch | Partly fixed | Unreadable statement rows give their own message; line differences are named when identity matches | F, L | Draft letters for reading-failure cases not redesigned |
| RT03 | Cosmetic name/provider differences stop review | Fixed with a caveat | Case, punctuation, "Last, First", titles, initials; network suffixes; a provider name cut short. Different people/providers still refuse | F, L, R (Taylor/Tyler, Morgan/Morgen, Jordan Lee, different provider refuse) | A first+last name match is accepted without requiring other corroborating identifiers; member/claim IDs stay exact and are not overridden |
| RT04 | Check passes without checking | Partly fixed | Arithmetic reports "Could not check" (status not_applicable) when no inputs exist | L, R | Not split into sub-checks; no dedicated "Not checked" state |
| RT05 | Price/units/date/payment differences missed | Partly fixed | Differences named per line (price, units, date, code on one side); bill vs statement insurance payment flagged | L: price, date, code, payment | Units change untested; no whole-claim amount when lines differ (by design) |
| RT06 | Intermittent "drawing took too long" | Partly fixed | Cancel and Retry with the same files; results from a cancelled run are ignored. Limits unchanged (20 s open, 30 s page, 120 s total) | Browser: cancel mid-run, late result not shown, retry gives $248; forced-timeout path | No automatic retry; OCR already running is not interrupted; background-tab case not tested |
| RT07 | Open model endpoint | Partly fixed | Origin allow-list, schema and 512-byte body limit, 120-token ceiling, 10 s model timeout, per-client 20/min, global 300/min and daily cap; counters durable through a REST store when configured, fail-closed on store error, in-memory otherwise | Mocked provider and mocked store (limits, fail-closed, origins, /api/step) | Needs the store credentials set on the real deployment; not run against a real store or the Vercel route
| RT08 | Duplicate warning vague | Partly fixed | Names code/description, date, amount and total | H06 still stops | Wording change not exercised on a dedicated fixture |
| RT09 | Coupon chosen over main balance | Partly fixed | Two different balances are a hard stop showing both (since v3) | F coupon fixture | Source locations not shown |
| RT10 | Denied claim has no distinct step | Partly fixed | Denied has its own explanation and next step (ask insurer why; ask provider about billing) | F, B | No draft letter to the insurer |
| RT11 | Comma-decimal money entry | Partly fixed | "84,00" explained; "84,000" asks you to confirm the $ value; malformed, over-limit rejected inline | Validation logic run in node | Not exercised in the browser; single-field entry only |

## Behaviour changes that loosen earlier safeguards (review these)
1. A missing statement date no longer blocks the comparison. It is shown as an assumption ("could not check that the bill is newer than the statement"). A bill dated before its statement still blocks.
2. An unknown network status no longer blocks. It is shown as an assumption. An explicitly out-of-network statement still blocks.

## Handoff items not done
Photography, atomic multi-field edits (only the payment is editable), editing a reading other than the payment, fresh held-out cases, per-case cold/warm timing, the Eleven report correction, page count on the upload cards.
