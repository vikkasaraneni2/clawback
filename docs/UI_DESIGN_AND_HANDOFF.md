# Clawback interface: design and handoff

## Start here

The application is plain HTML, CSS and JavaScript. There is no build step. Vercel serves `website/dist` and the existing `api/read.js` and `api/step.js` functions. Start with `website/dist/index.html` for the service journey, `website/dist/style.css` for the visual system, and `website/dist/app.js` for interactions and result rendering.

The Python reconciliation engine, runtime assets, server functions, model configuration and evaluation datasets are unchanged. The reader now supports cancellation and begins model extraction for each document as soon as its visible pages have been read; its OCR and source-verification rules are unchanged. The interface does not send billing messages or claim to recover money.

## The design

The entrance should make an anxious task feel manageable. The Big Sur photograph establishes space and calm; a directional ivory overlay gives text a dependable background. The headline, “A little clarity. A lot of relief.”, is followed immediately by a concrete explanation and two choices: review documents or try an example. A separate welcome screen would delay that decision, so the reveal is brief, nonblocking, and disabled with reduced-motion preferences.

Instrument Serif provides the editorial display voice. Manrope handles instructions, controls and financial explanations. Both are bundled locally; no external font service receives page requests. Deep green anchors actions, warm ivory provides the reading surface, and neutral supporting surfaces distinguish evidence without suggesting unsupported confidence. Corners, borders, spacing and focus rings follow one system. Monetary values use tabular figures where supported.

Photography appears on the entrance, where it has an emotional purpose. The document workspace uses clear, quiet surfaces so the result, calculation and original page remain the focus. There are no invented testimonials, accuracy claims or affiliation badges.

## Service journey

1. **Orient.** Explain the two documents and what a review can produce. Both the real example runner and a clearly labelled saved review are available.
2. **Prepare.** Tell the user where to obtain a bill and EOB. Show PDF, size, page and currency limits before selecting files. The intake count and next instruction respond to what has been selected.
3. **Review.** Show actual workflow stages and activity. There is no fabricated percentage. Cancel and retry remain available. The existing fallback is stated in the log when a model service is unavailable.
4. **Understand.** Put the amount, calculation and source page together. Automatically select the bill balance so the evidence column is useful immediately. Each source-backed figure opens its highlighted page.
5. **Correct.** Prefill the payment editor, validate the amount, update the calculation and message, and explain the change. User confirmations are labelled as confirmations rather than incorrectly highlighted as PDF readings. Corrections to the general readings panel still use the original reconciliation engine.
6. **Act.** Give the appropriate next step: a billing question, a record to retain, or the missing document to request. The user controls sending. Copy/download remain available for a real document review; synthetic messages are labelled as examples.

## Important interaction details

- The saved review renders its original sample PDF pages without OCR. It remains explicitly labelled as saved. Editing starts a fresh real example instead of submitting updates to an uninitialised worker.
- Sample PDF links follow the selected case (difference, match or wrong patient); they no longer all point to the discrepancy pair.
- A user-confirmed payment shows a confirmation panel. It must never point to an old amount on the PDF and call it the corrected amount's source.
- If payments exceed the EOB share, the displayed calculation uses a zero remaining share, matching the engine's `max(share - paid, 0)` rule.
- Cancelling a review discards the worker; the next run starts fresh. Selected intake files remain in the tab.
- Presentation view hides navigation and secondary details while retaining the result, equation, evidence and next step. Escape restores the normal view and toggle state.
- Privacy information appears at intake and in a keyboard-dismissible native dialog. PDF files stay in the tab; page text goes to the configured AI service. Do not describe the app as fully offline or imply that no sensitive text leaves the browser.
- Evaluation data are recorded results, not a claim that this UI release reran the model evaluation. The original failed cases remain visible. Horizontal table scrolling stays inside labelled, keyboard-focusable regions.

## File map

| File                                      | Responsibility                                                                     |
| ----------------------------------------- | ---------------------------------------------------------------------------------- |
| `website/dist/index.html`                 | Homepage, intake, progress shell, privacy, metadata                                |
| `website/dist/style.css`                  | Fonts, tokens, layout, responsive states, presentation, print, reduced motion      |
| `website/dist/app.js`                     | UI state, examples, workflow orchestration, evidence, corrections, evaluation view |
| `website/dist/entrance.js`                | Bounded, interruptible entrance animation                                          |
| `website/dist/read.js`                    | Visible-page OCR, per-document callbacks and cancellation                          |
| `website/dist/assets/clawback-mark.svg`   | Small circular brand mark and favicon                                              |
| `website/dist/assets/big-sur-morning.jpg` | Locally served licensed hero photograph                                            |
| `website/dist/assets/fonts/`              | Local WOFF2 fonts and accompanying OFL notices                                     |
| `docs/UI_VALIDATION.md`                   | What was actually tested and what remains pending                                  |
| `docs/ASSET_CREDITS.md`                   | Sources, licences and asset policy                                                 |

## Maintenance and release

Use the existing Vercel project. Do not replace its hosting identity, rotate its secrets or upload a second copy of the application to an unrelated service. Review the PR before merging; a branch push is not a production deployment.

For a local static preview, serve `website/dist`. In the managed development environment, use `sites-preview start <checkout>/website`. The static preview has no Vercel API routes and therefore exercises the stated built-in fallback. For provider-backed validation, use a properly configured Vercel preview and its existing server-side key. Never embed that key in the browser or repository.

Before a presentation, open the fresh discrepancy example, select the insurer share to show the evidence, change the payment from $20 to $30 and explain why the question changes from $248 to $258. Show the wrong-patient case as an example of withholding an amount. Use the saved review only as an explicitly identified backup.

Before further changes, inspect the current `main` revision so concurrent teammate edits are preserved. Keep the reconciliation code and its recorded evaluation evidence separate from a visual change. Recheck desktop, narrow mobile, source highlighting and correction provenance whenever the result DOM changes.

## Homepage entrance

`website/dist/entrance.js` coordinates a 2.8-second photographic reveal, separately paced headline lines and the sample result arriving last; the complete composition settles after about 3.2 seconds. On desktop the hero fills the first viewport beneath the navigation. Small screens keep the natural content height. The description, navigation and primary review controls remain immediately usable. Any pointer, keyboard, focus or scroll interaction ends the reveal immediately. Reduced-motion users and direct links to intake or results receive the settled page. The script waits at most 600 ms for the image and display fonts, with a bounded fallback; it does not make API requests or change the review workflow. CSS and JavaScript failure both leave the ordinary page usable.

## Review navigation and latency

A fresh review creates a `?view=review` history entry. Back restores the homepage; Forward restores the completed review from tab memory without another model call. Leaving an active review aborts the pending requests, stops OCR and the calculation worker, and ignores stale results. Forward after an interrupted run offers a deliberate retry. Reloading a review URL explains that documents are not persisted and lets the user start again. No document content, result or identifier is placed in browser history or local storage.

Fixed workflow prerequisites now execute directly. The model still reads both documents and can choose between unresolved clarification steps, but it is no longer called to select an action when only one action is permitted. The first document starts model extraction while OCR processes the second. A correction reuses the already-read documents and the existing calculation worker. The activity log records elapsed time; do not describe a recorded preview or a fallback run as a live-model benchmark.

The main result uses deep forest green with ivory type; evidence sits on a neutral surface. Print overrides restore dark text and bars on white paper. The colour system supports reading hierarchy rather than implying certainty or recovered money.

## Fast examples and presentation composition

The homepage now uses a full-width Big Sur photograph, deep ink-green shading and white type; the surrounding canvas is white. The result places a large amount and labelled calculation alongside magnified original-page evidence and the next action. The evidence crop uses the original rendered PDF pixels, with a padded highlight; the full page remains available.

“Try an example” and all three case cards load prepared OCR inputs, verify SHA-256 hashes against the bundled original PDFs, and run the current Python comparison engine. This avoids OCR and model latency in a brief presentation without displaying a stored answer. The result explicitly says “Preloaded sample · live calculation.” “Run full PDF review” runs the complete reading path. User uploads always follow that complete path. Missing or stale prepared inputs fall back to full reading.

To regenerate the inputs after changing any sample PDF, run `python scripts/prepare_presentation_examples.py` with PyMuPDF and Tesseract available. Commit `website/dist/sample/preloaded.json` and all six original-page WebP renders in `website/dist/assets/sample-pages/`. The generator stores text, coordinates, confidence and hashes, not expected results. Test all three examples against the current engine after regeneration.

The calculation worker warms after the homepage loads (unless data saving is enabled), without loading private documents or making model requests. Subsequent examples reset its document state. Cancelling or failing a worker discards it; retry starts a fresh worker. Cached completed reviews live only in tab memory. The saved-review route uses prerendered original sample pages and remains separately labelled.

For the short stage walkthrough, open “Find a discrepancy,” enable Presentation view, select the $84 patient share to show the source, and correct the recorded payment to $30. The difference becomes $258 and the remaining share $54, with the user correction labelled. “Explore a completed review” remains a clearly identified saved fallback.

## Source-page visibility correction

The original document page is visible by default for every amount selection. Magnification is optional below it. The next step sits under the calculation so the full document stays in view. Highlighting uses a translucent wash and left-edge marker rather than a border through the text. The crop frame has no layout border, keeping page-image and overlay coordinates aligned.

## Example walkthrough timing

The first successful quick run of each example in a tab has a four-second reveal budget, including calculation time. Once the calculation finishes, a labelled walkthrough explains the actual document check, balance result and next step. “Show result now” skips it. Repeat runs, corrections, full PDF reviews and uploads receive no added wait; reduced-motion preferences also bypass it. If computation consumes the budget, the result appears without a walkthrough. Back and Cancel remove all walkthrough timers and controls. The activity log reports computation time, excluding the presentation pause.
