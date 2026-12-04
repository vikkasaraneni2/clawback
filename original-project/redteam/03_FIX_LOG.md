# Reproduction and repair log

This log distinguishes findings from internal validation from any findings received at the event. It contains no report about another team's app.

## Completed internal repairs

| ID | Observed problem | Repair | Evidence | Remaining limit |
|---|---|---|---|---|
| CB-01 | A current bill could be compared with an unrelated visit when only totals were used | Require compatible identity and complete matching service groups | Wrong-visit and identity-conflict tests; built-in wrong-visit example | Exact matching can withhold a valid claim after OCR errors |
| CB-02 | Arithmetic-based OCR correction could hide a genuine source inconsistency | Preserve source digits; do not infer a quantity to force a price identity | Reader regression tests | A person may need to correct uncertain amounts |
| CB-03 | Several flags can describe the same money | Headline comes from one whole-claim calculation | Exact amount tests; example shows two findings but one $248 difference | It is a discrepancy, not recovered funds |
| CB-04 | Approval could become stale after a changed review | Bind to revision, session, draft, recipient and content; consume once | HTTP approval, edit, replay and cross-session tests | Real delivery remains sandboxed |
| CB-05 | First challenge run accepted a one-page file labeled “Page 1 of 2” | Fix whitespace handling in the printed-page-count pattern | Case 11: first run failed, later run passes; four page-count unit cases | OCR can still misread the printed count |
| CB-06 | Missing or unreadable extra EOB rows could be ignored | Treat unrecognized dated amounts as incomplete rows | Malformed extra-row reader test | Some layouts still require a clearer or more complete source |
| CB-07 | Reading and request intake needed explicit stopping points | Isolated reader termination; body byte/time/concurrency bounds; bounded model loop | Timeout, streamed-body, concurrency and repeat-tool tests | Not a production load or native-parser security audit |

## Open internal issue

**CB-08 — low-resolution scan.** In challenge 09, OCR reads `80053` as `60053` on the bill and reads a one-page footer incorrectly. The app withholds the whole-claim amount. This is a functional miss, not a successful automatic review. The source viewer and unmatched-row explanation help locate the problem; a clearer copy is currently required. A future OCR repair must not silently force the documents to match.

## Incoming event findings

| ID | Input / reproduction | Expected vs observed | Severity and impact | Owner | Fix | Regression | Re-test result |
|---|---|---|---|---|---|---|---|
| | | | | | | | |

## The 105-minute iteration block

| Minutes | Objective |
|---|---|
| 0–15 | Reproduce findings; separate wrong decisions, security failures, usability issues and documented limits |
| 15–25 | Select the highest-impact reproducible issue; preserve the failing input and expected outcome |
| 25–70 | Implement a focused repair and a neighboring regression case; keep a known working version available |
| 70–90 | Re-run affected tests, critical workflows and any changed document evaluation |
| 90–105 | Verify from a fresh session, update measured results and scope, and record exactly what changed |

A test that no longer reproduces should not be labeled fixed without an explanation. A scope restriction can be an honest mitigation if the product communicates it clearly; it should not be presented as having solved the excluded task.
