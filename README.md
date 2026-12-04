# Clawback v3 (shareable build)

[Open Clawback](https://clawback-bill-review.bsmilen.chatgpt.site/) · [View the completed sample](https://clawback-bill-review.bsmilen.chatgpt.site/?view=sample)

Choose **Run sample review** on the homepage to see the agent work through two sample PDFs. **View sample review** opens a saved result.

## Package contents

- **website/** contains the current browser app, source PDFs, OCR engine, reconciliation code, and bundled runtime assets.
- **agent-server/** contains the deployed worker and hosting manifest. The model selects permitted tools using workflow status and question categories. The browser reads the documents and calculates amounts.
- **original-project/** preserves the teammate handoff, including the Python app, automated tests, sixteen paired PDF challenges, evaluation records, and red-team materials.
- **hackathon/** contains the supplied event brief.

## Local preview

From this folder, run `python3 -m http.server 8000 --bind 127.0.0.1 --directory website/dist` and open http://127.0.0.1:8000/. The hosted worker accepts the production website origin. Local previews use the browser fallback unless you configure a development worker and origin.

## Deployment

The two .openai/hosting.json manifests identify the existing site projects. The website serves website/dist. The worker entry point is agent-server/dist/server/index.js. Set OPENAI_API_KEY as a server-side secret and CLAWBACK_AGENT_MODEL as a worker environment variable (deployed model: gpt-4.1-mini). A separate deployment needs its own hosting identities, allowed frontend origin and backend URL in the browser code and content security policy.

## Validation history

The original local report recorded 15/16 frozen cases passing. An earlier hosted release passed 16/16. The latest model-directed workflow was verified end to end with the $248 sample. The full suite has not been rerun on this release. The historical reports in original-project refer to that earlier implementation. The two-minute submission video is outstanding.

## v3 changes
- Reader accepts `Member name` and `Date issued`-style labels; duplicate charges are named; two different values for one amount block the review instead of guessing.
- Browser OCR has time limits (20 s open, 40 s per page, 120 s total).
- Model worker rate-limits per client (20/min) plus a global cap.
- `heldout-eval/` has the 10-case held-out set, runner and report. The live site only changes after you redeploy `website/dist` and `agent-server/dist`.
