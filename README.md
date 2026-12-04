# Clawback

A clearer view of your medical bill. Clawback compares a provider bill with its matching insurance statement, shows the evidence behind the amounts, and prepares a question for billing when a difference needs explaining.

**Start here:** [Design and implementation handoff](docs/UI_DESIGN_AND_HANDOFF.md) · [Validation and remaining checks](docs/UI_VALIDATION.md) · [Asset credits](docs/ASSET_CREDITS.md)

Production site: https://clawback-bill-review.vercel.app/

## Application map

- `website/dist/`: browser application, local fonts and imagery, sample PDFs, OCR, PDF renderer and Python reconciliation runtime.
- `api/read.js` and `api/step.js`: Vercel server functions for document reading and constrained workflow decisions. Keep `OPENAI_API_KEY` server-side.
- `vercel.json`: serves `website/dist`; no frontend build step.
- `RED_TEAM_LEDGER.md`: existing findings and remediation record.
- `heldout-eval/`, `original-project/` and `hackathon/`: prior implementation, evaluation and event materials.

## Preview and review

Serve `website/dist` with a static server. In the managed development environment, use `sites-preview start <absolute-checkout>/website`. Without the Vercel API routes, the examples use the existing built-in fallback. A static preview does not validate the live model service.

The homepage offers three real example runs and a clearly labelled saved review. The saved review includes source PDF pages but is not a fresh evaluation. Presentation view keeps the amount, calculation, source and next step together. Press Escape to return to the normal review.

PDF files remain in the browser tab, while page text is sent to the configured AI service for reading. The app checks returned amounts against the page and computes balances with deterministic code. It sends no message to a provider. A difference is a question to investigate, not a claim of recovered money.

Browser Back returns to the homepage; Forward restores a completed review in the same tab. Leaving an unfinished review cancels its pending work. Fixed workflow steps run directly, while document reading overlaps across the two PDFs. Corrections reuse the existing readings. The original PDFs are still scanned and the reconciliation engine still checks every amount; fresh examples are not replaced with saved answers. See the validation document for observed timings and remaining checks.

[Previous release notes](docs/PREVIOUS_RELEASE_README.md) retain the earlier deployment and validation history; some historical URLs refer to the earlier hosting environment.
