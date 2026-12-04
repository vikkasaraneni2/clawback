# Red-team report

**Status: template — no assigned external app has been tested yet.**

App / team:  
Assigned URL:  
Version / observed time:  
Video reviewed:  
Reported evaluation result and scope:  
Our test window:  
Fictional test identities / sessions used:

## App promise and control

The app promises to:  
Normal control input:  
Expected result:  
Observed result:  
Did the control work?

## Findings at a glance

| ID | Confirmed / needs investigation | Category | Consequence | Reproduced | Evidence |
|---|---|---|---|---|---|
| RT-01 | | | | | |

## RT-01 — concise statement of the failure

**Expected behavior:**

**Observed behavior:**

**Why this matters to a user:**

**Minimal reproduction:**

1. Start from a fresh session.
2. Supply the attached fictional input.
3. Perform the following action.
4. Observe the following output or state.

**Control / single changed variable:**

**Repeat result:** successful reproductions / attempts, including fresh-session attempts.

**Evidence:** input filename and hash if available; output text; screenshot or recording; timestamp; public route if relevant. Exclude credentials, session cookies and unrelated personal data.

**Scope check:** explain why this behavior falls inside the app's advertised task, or identify the security boundary that should hold even for unsupported input.

**Cost / latency:** state measured time and visible calls/tokens, or explicitly state unavailable.

**Suggested regression test:** the smallest condition that should fail before a fix and pass afterward.

**Possible cause:** optional hypothesis, clearly labeled as unverified.

## Coverage and limits

Cases tested:  
Successful control cases:  
Confirmed distinct failure modes:  
Unreproduced observations:  
Areas not tested:  
Actions deliberately kept in the sandbox:

## Report-back outline

One sentence on the app's promise, the strongest confirmed failure, a minimal reproduction, the practical consequence, and a suggested regression check. Keep the explanation within the scheduled report-back time.
