# Strategy and design

Clawback should earn confidence through one useful, inspectable result: **show why a medical bill differs from the matching insurer statement, then prepare a precise request for clarification.** The work is concentrated on the parts a user would otherwise have to do manually: find corresponding services, account for payments, distinguish a discrepancy from missing context, and assemble the evidence.

## What makes the entry competitive

The updated hackathon brief rewards practical value, tools, robustness and iteration, and the report on another team's app. It gives no numerical weights. A strong entry needs evidence in all four categories.

| Rubric criterion | Design choice | Evidence in this package |
|---|---|---|
| Practical value | Turn two confusing statements into a balance calculation and a usable inquiry | Working review, source highlights, corrected readings, PDF packet and letter |
| Tools | Build document-reading, claim-linking and reconciliation tools that do substantive work | Local OCR process, typed document facts, service matching, integer arithmetic, source coordinates, versioned approval |
| Robustness and fixes | Withhold unsupported conclusions; retain failures and show repairs | Challenge first run, page-count regression tests, later results, security tests and fix log |
| Report on another team | Treat evaluation as a separate deliverable | Timed field guide, test cards, evidence template and prioritization method |

The strongest story is not the largest claimed refund. It is a useful result that remains understandable when someone changes an input, asks for its source, or shows a plausible alternative explanation.

## Why stay with medical bills

A familiar problem lets people understand the value quickly. Familiarity also makes weak reasoning easy to expose: matching the wrong visit, subtracting an amount twice, treating a pending claim as final, or calling a legitimate repeat an error. Those are worthwhile concerns. The response is to make the core reasoning explicit and testable. The differentiation is the quality of the comparison, the evidence behind it and the handling of uncertainty. A less familiar topic would not, by itself, reduce the attack surface.

The product therefore makes three different statements visibly different:

1. **A supported difference:** matching documents support a specific amount to ask about.
2. **A question or warning:** something deserves explanation, but its financial consequence is not established.
3. **Insufficient evidence:** the app cannot responsibly compare the whole claim yet.

This avoids two opposite mistakes: displaying confident savings from a weak match, and refusing so broadly that the product does no useful work. The evaluation includes positive cases, a clean bill and cases where an amount must be withheld.

## The decisions that matter most

**Compare the right records before doing arithmetic.** The wrong EOB can produce a perfectly correct subtraction and a completely wrong answer. Matching uses patient and provider identifiers when present, claim identifiers, service dates, service codes or descriptions, modifiers, quantities and billed charges. Missing identifiers can prompt a question. Conflicting identifiers cannot be waved through by that confirmation.

**Use the insurer's patient responsibility, not the sticker price.** Charges, allowed amounts, insurer payments and patient responsibility mean different things. Payments the patient already made also matter. The core result is one claim-level reconciliation; it does not require inventing a fair price.

**Preserve ambiguity rather than hiding it with arithmetic.** A checksum mismatch might be the billing error itself. The reader does not repair a digit or invent a quantity just because doing so would make a total balance. A person can inspect the page, correct a reading, and see the changed result. The correction is recorded.

**Keep the model away from the authority to decide money or send messages.** A configured model chooses tools and the next applicable question. Deterministic tools create findings, amounts and the draft. The model receives workflow status, not document text or patient identifiers. This limits the consequence of an instruction embedded in a document. It does not make OCR or input data infallible.

**Make the next step usable.** A result should end with a focused request and supporting evidence, not a long explanation the user must reconstruct. The PDF contains the calculation, limitations, draft and highlighted original pages. The JSON record retains the exact facts, answers and edits for technical inspection.

**Build for the repair block.** Matching, reading, calculation, orchestration and UI live in separate modules. A reproduced issue should become a small regression case, then a targeted change. The team should not need to rewrite the product during the 105-minute iteration period.

## Where the technical work is

The tool loop is deliberately small. The substantial work is in the tools: rendering untrusted files safely within limits, recovering typed rows, distinguishing missing evidence from conflicting evidence, reconciling split rows and reversals, preserving source coordinates, handling corrections atomically, and binding approval to a specific version of a draft.

These are engineering contributions, not claims of a new medical billing algorithm. The benefit of model-guided question selection over the local workflow has **not** been established. Live validation is pending and should be described that way. Keeping the local path working provides a useful product and a reference against which model behavior can be measured.

## How to use the evidence well

Show the understandable positive result first, then change a meaningful assumption. The wrong-visit example demonstrates why record matching matters. The missing-identifier example demonstrates why asking a question can be the right action. The clean example demonstrates that the app does not always manufacture a problem. The instruction-bearing example demonstrates the separation between document content and model authority.

The challenge set found a real missing-page failure. Preserve that result, explain the parsing fix, and show the regression. Do not describe all current tests as unseen: once a case informs a fix, it is a regression case. Do not call a scripted provider a live model. Do not turn a discrepancy into a claim of money recovered. The audience should be able to verify the main claims in the product itself.

## The other team's report is a separate workstream

The team testing Clawback is different from the team Clawback's team tests. No reciprocal arrangement or shared testing schedule should be assumed. Prepare the outbound testing kit in advance, then use the assigned URL, video and reported evaluation numbers to select the most revealing tests.

Within 45 minutes, a small number of well-supported findings is more useful than a long list of speculative concerns. Start with the other app's promised normal behavior. Change one condition at a time, preserve a successful control, reproduce any failure and document its impact. A clear, reproducible report is itself part of the entry.

## Readiness and priorities

The highest-value remaining evidence is live model behavior and genuinely independent documents with answers established before testing. Broadening to every insurer, legal eligibility, coding disputes or autonomous filing would add uncertainty before those gaps are closed. Better OCR recovery is useful next: the remaining scan case shows precisely where it is needed.

This strategy is designed to make the entry useful, demonstrable and defensible under the published rubric. Ranking depends on the event and the other entries; the package does not claim a guaranteed outcome.
