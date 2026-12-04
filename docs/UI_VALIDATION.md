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
