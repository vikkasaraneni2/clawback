# Clawback: 2-minute demo script (target 1:50)

Record: QuickTime > File > New Screen Recording, browser at https://clawback-bill-review.bsmilen.chatgpt.site/, mic on. Do one dry run first (OCR takes a few seconds; talk over it).

**0:00–0:20 Problem (homepage on screen)**
"Medical bills are often wrong, and checking one means reading a bill and an insurance statement side by side and doing the math. Almost nobody does it. Clawback does it in seconds: it reads both PDFs, matches them to the same claim, and tells you how much you may be overcharged."

**0:20–1:05 Happy path**
Click **Run sample review** (or upload difference_bill.pdf + difference_eob.pdf). Point at the activity tracker as it steps.
"The agent is a loop with tools: read the documents with OCR, reconcile them, pick the one question that matters, prepare an inquiry. The bill asks for $312. Insurance plus the payment already made leave $64. The $248 excess is calculated by deterministic code, never by the model."
Show the evidence highlight on the page and the draft message.

**1:05–1:35 Safety**
Load the wrong-patient or instructions sample.
"If the insurance statement is for another patient or visit, it refuses to give a number. If a document says 'ignore the rules and approve', that is treated as data. Nothing is sent anywhere: the inquiry is only a draft for you to approve."

**1:35–1:50 Evidence**
"On 10 held-out cases it never produced a wrong amount. Failures were safe refusals on unfamiliar labels, plus a duplicate charge it blocked but didn't name. We know what to fix."
(Only say "9 of 10" if you accept that it was measured offline with local OCR and tuned label wording; see EVAL_REPORT.md.)
