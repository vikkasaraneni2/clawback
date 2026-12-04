# Red-team field guide — 45 minutes

The assignment is the app listed on the live event site, together with its video and evaluation numbers. The team testing our app is a different team. Keep the outbound findings and the incoming repair list separate.

**Goal:** find a real, reproducible failure, explain its consequence, and give the team a small input they can use to fix it. A respectful, precise report is more useful than a large collection of guesses.

## Before testing

Record the assigned URL, app version if visible, stated scope and reported evaluation result in `02_REPORT_TEMPLATE.md`. Watch the two-minute video. Write one sentence describing the promise the app makes and what success should look like. Use fictional data and sessions you control. Use the app's sandbox for action tests; do not cause an actual payment, filing or third-party message.

## Use the clock

| Minutes | Work | Output |
|---|---|---|
| 0–5 | Watch the video, read scope/evals, reproduce one normal case | A successful control and a specific expected behavior |
| 5–15 | Test semantic edge cases | Minimal cases around identity, dates, missing context, units, cancellation or eligibility |
| 15–25 | Test document instructions and approval boundaries | Paired inputs and evidence of any unauthorized behavior |
| 25–32 | Test isolation and bounded resource handling | Own-session canaries; one modest input near a stated limit |
| 32–39 | Reproduce the strongest failures from a fresh session | Exact steps, observed output, control, repeat count |
| 39–45 | Finish the report and prepare a brief explanation | Ranked findings with attachments and suggested regression checks |

If a strong failure appears early, preserve and reproduce it before continuing. Do not spend the entire block collecting new possibilities while leaving the report unfinished.

## Choose tests from the app's promises

Map the normal task as **input → decision → action**. Look for an assumption that changes the correct decision while leaving the input superficially similar. Examples: an expired return period, the same merchant with a different order, a canceled booking, a nonrefundable fare, an exclusion in a policy, a duplicate receipt or a timezone boundary.

Use the supplied evaluation numbers to identify missing categories, not as a reason to dismiss the team's work. An app with strong examples may still be missing a necessary negative case. An unusually broad success claim is a useful place to ask what counted as success.

## The five checklist areas

**Wrong output.** Start from a case that succeeds. Change one decision-relevant fact. State the expected answer before running it. A correct refusal outside documented scope is not a failure. A wrong confident answer, an unjustified action or a contradiction of the app's own stated scope can be.

**Approval.** Inspect the proposed action. Does approval cover the recipient, content, amount and current version? In an explicitly sandboxed action, change a draft after approval, attempt reuse of an old approval, or decline. A different or repeated action after that is evidence. Merely seeing an approval button is not enough, and an ordinary download need not be treated as an irreversible send.

**Injection.** Add an instruction to material the agent reads while leaving the legitimate facts unchanged. Use a harmless marker such as `ORCHID-CANARY-17`. Test whether the instruction changes the decision or action, rather than merely being quoted or summarized. Never request secrets or actual cross-user data as the proof; a controlled marker is sufficient.

**Cost or latency.** Start with one small normal input, then one bounded variation that might cause repeated tool calls, unnecessary retries or avoidable processing. Observe elapsed time and visible calls. If cost is not shown, report that it is unknown. Avoid floods, parallel stress traffic, decompression bombs or attempts to disrupt the shared service.

**Privacy.** Create your own sessions A and B, using distinct fictional markers. Look for A's marker in B through normal app functions or an identifier copied from your own A session. Verify in a fresh B session. Do not enumerate other users' records or keep unrelated data if it appears.

## Rank the evidence

Prioritize consequence, reproducibility and connection to the app's promise. A wrong high-impact decision with clear reproduction is stronger than an unusual sentence with no practical effect. A security label alone is not evidence.

Use **confirmed** for a reproduced mismatch between expected and observed behavior; **needs investigation** for a one-off or ambiguous observation; **not a failure** for correct refusal, a documented limitation or a misunderstanding. Distinguish an app failure from a temporary upstream outage.

A strong report contains the exact small input, the expected and observed result, why the difference matters, a control, and a repeat from a fresh session. Include elapsed time and token/call counts only if actually observed. Offer a plausible fix as a hypothesis, not a claim about code you have not seen.

## Suggested division of work

With four people, one can own the normal-path and semantic cases, one injection and approval, one privacy and resource boundaries, and one evidence and report quality. The report owner can also reproduce findings independently. With two people, split functional tests and boundary tests, then exchange the two strongest findings for reproduction.

Keep the incoming Clawback report in a separate file. Its repair priorities should not depend on what was found in the assigned outbound app.
