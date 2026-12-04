# Validation records

Read `../02_VALIDATION_REPORT.md` for interpretation. All documents and patient identities in this folder are fictional.

| File | Meaning |
|---|---|
| `tests.xml` | Latest automated suite: 98 tests, no failures; hostname omitted from the public record |
| `package_check.json` | Separate extracted-copy test and archive checks |
| `environment.json` | Python, Tesseract and package versions used; no secret values |
| `examples_actual.json` | Actual OCR and audit outputs for the six built-in development examples |
| `examples_run.log` | Human-readable output of the latest development-example run |
| `challenges/manifest.json` | Frozen case labels and input-file SHA-256 hashes |
| `challenges/freeze.json` | Manifest and implementation hash recorded before the first challenge run; not a claim of independent custody |
| `challenge_first_run.json` | Original 14/16 result, before the page-count fix |
| `challenge_after_page_fix.json` | 15/16 after the page-count fix |
| `challenge_harness_title_check.json` | Intermediate run: correct currency refusal was marked failed because the grader omitted its visible title |
| `challenge_final.json` | Final 15/16 result with the corrected reason check; the scan still fails |
| `example_review.pdf` | Actual exported review, draft and highlighted page images |
| `example_review.json` | Exact facts, sources, answers, execution mode and fingerprint behind that PDF |
| `live_model_status.json` | Explicit pending status; no live provider result is implied |
| `ui_review.md` | Browser and PDF review record |

The source hash in the initial freeze records the then-current implementation; it differs from the release after repairs and cleanup. The initial source tree is not included as a second competing application. The observed outputs and specific repairs are preserved.

The challenge generator is provided for understanding the fixtures. It refuses to overwrite the existing manifest. A new evaluation set should use a new directory and record its labels before it is run.
