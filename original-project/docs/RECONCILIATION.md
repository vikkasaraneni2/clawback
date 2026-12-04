# Reconciliation: the logic and its limits

The core question is narrow: **does the current bill request more than the remaining patient share on the matching insurance statement?** It is not a calculation of the hospital's fair price or the amount a patient is legally entitled to recover.

## 1. Establish the same claim

For each active service row, construct the key

\[
k=(\text{service date},\ \text{code or normalized description},\ \text{modifiers}).
\]

Within each key, retain the sum of quantities and the sum of billed charges. The complete map on the bill must equal the complete map across the supplied EOBs. A partial match is insufficient for a whole-bill comparison.

This permits one EOB row to represent several corresponding bill rows without inventing a per-row allocation of patient responsibility. It does not solve arbitrary fuzzy entity matching. Different codes, dates, quantities, modifiers or aggregate charges prevent the comparison.

Before grouping, exact positive/negative reversal pairs cancel when date, service, modifiers, quantity and absolute amount agree. An unmatched credit remains in the comparison. This is an accounting operation, not a guess about the clinical meaning of the services.

Patient, member, provider and claim identifiers are also compared when available. Conflicts block. Fully matching patient, provider and claim identifiers establish the stronger automatic path. If an identifier is missing but the service maps agree, the user can confirm the claim. A confirmation cannot override a visible identifier conflict.

Multiple EOBs carrying the same claim identifier are rejected as overlapping versions. For multiple different claims, the combined rows must match the bill exactly and any missing whole-bill identifier must be confirmed. Complex coordination-of-benefits or secondary-insurer situations remain outside the validated scope.

## 2. Check ordinary explanations

The current rule requires a complete supported bill, a final in-network claim, readable service rows, consistent totals, an appropriate statement chronology and a known amount already paid by the patient. A previous balance, incomplete table, pending claim, denial, different currency or newer EOB can explain why a subtraction is misleading.

Unknown payments are not treated as zero. Unknown network or final status prompts a question. An explicitly out-of-network or pending claim remains blocked even if the user tries to confirm the ordinary in-network path.

The printed page-count gate now recognizes both `Page 1 of 2` and slash variants. OCR can still misread the count itself. The remaining low-resolution challenge reads a code incorrectly and also misreads the footer; a clearer source is required.

## 3. Calculate once

All amounts are integers in cents. Let:

- \(B\): the provider's current balance;
- \(P\): patient responsibility across the matching final EOB rows;
- \(A\): payments already made toward this bill.

Then

\[
R=\max(P-A,0),\qquad D=\max(B-R,0).
\]

\(R\) is the remaining patient share implied by these documents and payments. \(D\) is the excess balance to ask the provider to explain. A negative balance or payments above the stated responsibility do not automatically become a refund claim.

Example: the insurer lists **$84**, the patient has paid **$20**, and the bill requests **$312**. The remaining share is **$64** and the difference is **$248**. A separate balance-arithmetic flag may describe the same discrepancy. Adding that flag to $248 would double count it.

`None` means the prerequisites for an amount were not established. `0` means the supported comparison found no excess. Those outputs are deliberately different. A zero result does not prove every billed service or coverage decision is correct.

## 4. Keep warnings separate from money

A repeat charge may be legitimate. A missing code on an EOB may reflect an incomplete claim. A line-price mismatch may reflect OCR or column interpretation. These issues can support a question without supporting a claim of savings.

The headline therefore comes only from the reconciliation above. No Medicare fee schedule, coding edit, unusually high sticker price or sum of flags determines it. No tolerance or rounding threshold turns a mismatch into a match: a one-cent difference remains one cent.

## 5. Preserve evidence and user assumptions

Each reading can carry a document ID, page number, normalized bounding box and visible text. A manual correction preserves the original source and labels the changed value as user-supplied. Answers and corrections belong to a review revision; any change invalidates the prior draft approval.

The method establishes consistency between supplied records under stated assumptions. It cannot detect a carefully forged pair of internally consistent documents, establish medical necessity or adjudicate coverage. Those are different tasks requiring independent evidence.
