# Interface validation — December 4, 2026

Base: `99214d600e52cd2f309cd185ecb3d9b686467a63`.

The following checks used the actual browser application in the managed static preview. There was no provider key in this preview; fresh example runs used the existing built-in reader and reconciliation fallback. These checks are UI regression evidence, not an independent accuracy benchmark.

| Check                               | Observed outcome                                                                                                |
| ----------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| Desktop homepage                    | Photograph and local fonts loaded; text remained legible over the overlay; primary actions visible              |
| 390 px and 768 px frame viewports   | Responsive navigation, type, examples and input layout rendered; mobile sample-card overlap found and corrected |
| Fresh discrepancy example           | $248 difference, $312 bill, $64 remaining share; expected-outcome check passed                                  |
| Payment correction, $20 to $30      | Recomputed $54 remaining share and $258 difference; change explained in the result                              |
| Fresh matching-balances example     | $0 difference; $174.20 bill and remaining share; expected-outcome check passed                                  |
| Fresh wrong-patient example         | No amount; both differing names displayed; expected-outcome check passed                                        |
| Saved review                        | Clearly labelled; actual sample pages rendered; bill and EOB source highlights switched through the equation    |
| Selected sample PDF links           | Matching and wrong-patient cases linked to their own PDFs                                                       |
| Privacy dialog                      | Opened, focus contained by native dialog, Escape returned to the trigger                                        |
| Evaluation page                     | Existing 10-case table and 18 development-fixture rows loaded; recorded-results caveat visible                  |
| Presentation view, 1280 × 720 frame | Amount, equation, source and next step visible; exit control restored normal view                               |
| JavaScript                          | `node --check` passed for application and unchanged reader/worker files                                         |

## Pending checks

- **Native file-picker upload:** the browser approval gate rejected the attempt to attach a synthetic PDF to the local preview. It was not bypassed. The chooser opened and the empty intake state was inspected; an actual selection/removal/replace cycle remains to be checked manually.
- **Provider-backed model run:** not available in the static preview. The existing Vercel API functions are preserved, but no new live-model accuracy claim is made.
- **Physical-device and assistive-technology coverage:** frame viewports are useful layout checks, not a replacement for iOS Safari, Android or a screen-reader audit. Print styling is supplied; a physical print was not tested.
- **Full red-team corpus:** existing data and fixtures are preserved; the entire historical suite was not rerun for this visual change.

## Quick acceptance before merging

1. On the Vercel preview, add the two synthetic PDFs in `website/dist/sample`, remove and replace one, then review them.
2. Confirm the provider-backed run reaches the expected outcome and that the source highlights correspond to the selected amounts.
3. Correct the payment, inspect the updated draft, and verify that the correction is labelled as user-supplied evidence.
4. Check the phone layout, reduced-motion setting and presentation view on the team's actual presentation machine.

## Entrance refinement

The opening now reveals the photograph, then the two headline lines, then the sample result. The animation is bounded, interruptible and skipped for reduced motion or direct links. This change affects `index.html`, `style.css` and the small `entrance.js` controller; the bill-review application and calculation engine are unchanged.

## Navigation, speed and entrance follow-up

Base: `2d378dac38c192ab3d1a32d287d4b33d4a0a3b27`.

- Browser Back during a running example returned to an enabled homepage. Forward showed a stopped-review explanation and an explicit retry button. Retry completed correctly.
- Back after a completed review returned to the homepage. Forward restored the result and highlighted source without another run. Editing the payment after this restoration still produced $258 difference and $54 remaining share.
- A fresh discrepancy run in the static preview completed in 11.8 seconds with the built-in reader. Its payment correction completed in under 0.1 seconds. These are single local observations, not a live-service speedup ratio.
- The wrong-patient example still withheld an amount, displayed both names and passed its expected-outcome check.
- The desktop result and the full-height opening were inspected in the browser. Reduced-motion and direct-link bypasses remain in place; all motion can be interrupted.
- Syntax checks passed for `app.js`, `read.js` and `entrance.js`.

The change removes forced-action model round trips and overlaps OCR with model extraction; it does not substitute a saved answer for a fresh example. Live timing depends on the browser, network and provider. A 3–6x speedup has not been established by these local checks.

The concurrent summary-box reader merge (`f073b1a`) was preserved, including its engine archive, typed-number checks and guided correction UI. The discrepancy example was also checked against that engine. The matching-balances example passed its expected-outcome check.

## Presentation example and visual refinement

Base: `adf56d80e6f2a73db00f9580bc4797858675ef3a`. Its signed API-session flow and latest comparison engine are preserved.

- The “Find a discrepancy” quick example completed in **1.3 seconds** in the browser preview and passed its expected-outcome check: $248 difference, $312 bill, $64 remaining share. This mode uses pre-read synthetic pages and a fresh calculation; this timing is not a model-extraction benchmark.
- Changing the recorded payment from $20 to $30 produced a $258 difference and $54 remaining share. The activity log rounded the calculation to 0.0 seconds.
- Browser Back returned to the enabled homepage. Forward restored the corrected $258 result, original bill evidence and quick-example label.
- The prepared inputs were also checked directly against the current engine: discrepancy = 24,800 cents, matching balances = 0, wrong patient = blocked with no amount. The $30 correction produced 25,800 cents and a 5,400-cent remaining share.
- The dark, edge-to-edge photographic entrance was inspected at desktop, 390 px and 768 px frame widths. The result layout was inspected at desktop and 1280 × 720 in presentation mode. Source magnification, selection of the EOB share, and the billing message were checked visually.
- Example controls start disabled until their handlers are attached, preventing an early click from being lost during startup.

These are focused regression checks of the presentation flow. Pending upload, provider-backed and physical-device checks above remain pending.

## Four-second example walkthrough

Checked in the browser against the full-document visibility fix (`44b5955`): the first discrepancy example revealed its result after 4.1 seconds including automation overhead; a repeat run took 0.23 seconds. Correcting the payment to $30 immediately produced $258 difference and $54 remaining share. “Show result now” revealed the matching-balances result without waiting. The wrong-document walkthrough described the actual name mismatch and withheld amount. Back during that walkthrough removed its controls and restored enabled example buttons. Syntax and whitespace checks passed.
