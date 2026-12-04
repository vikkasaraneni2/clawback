# Specification traceability

This package was designed against the supplied **HODL-Hackathon-updated.pdf**, three pages, headed “HODLHack — Friday 4 December.” The document itself labels the course 15.773. The product does not depend on a course-number interpretation.

| Requirement | Source location | Package response | Status |
|---|---|---|---|
| A practical personal agent | Page 1, section 1 | Medical-bill comparison and next-step inquiry | Implemented locally; user-value time savings not yet measured |
| Working app at a public URL | Page 1 and page 2, section 6 | Runnable FastAPI web app and portable container configuration | Public deployment not performed |
| Loop + prompt + substantive tools | Page 1, section 2 | Bounded tool loop; OCR, matching, checks, questions and request tools | Implemented; live model validation pending |
| Sandbox or approve real-world actions | Page 2, section 3 | Sandbox outbox with exact-draft approval | Implemented and locally tested |
| Cases, success definition, measured rate, named failures | Page 2, section 4 | Frozen internal challenges, first results, later results, regressions and failure log | Local evidence recorded; independent cases pending |
| Two-minute recording and app URL | Page 2, section 6 | Runnable product and review examples support later preparation | Recording and submission not included |
| Outbound and inbound red-team assignments differ | Page 3, section 7 | Separate field guide and incoming repair log | Prepared; external testing awaits assignment |
| Four judging criteria | Page 3, section 8 | Strategy document maps each to a concrete artifact | Covered in package design |

## Event timing reflected in the documents

The handout gives Friday 4 December, 8:45 a.m.–4:00 p.m. It posts assignments and running order at 9:00–9:10; red-teaming is 9:15–10:00; report-back is 10:00–10:05 and 10:10–10:15; iteration is 10:15–noon. Lightning presentations run 12:30–2:30 with three minutes per team, followed by top-ten finals at five minutes per team. Times are hard stops. The red-team kit uses **45 minutes**, and the repair plan uses **105 minutes**.

The handout's registration deadline is printed as December 8, after the December 4 event. This inconsistency does not change application design; follow the live event site and teaching team's current logistics. The kit does not invent the forthcoming event URL, assignment, scoring weights or a completed external report.

