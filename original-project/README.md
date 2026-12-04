# Clawback

**Understand a medical bill, see the evidence, and prepare the right question for billing.**

Open **[00_START_HERE.html](00_START_HERE.html)** for the short visual guide. The project runs locally without an API key. It includes an optional model-driven tool loop; live model validation is **pending**.

## Where to look first

| If you want to… | Open this |
|---|---|
| Understand the product and competition strategy | [01_STRATEGY_AND_DESIGN.md](01_STRATEGY_AND_DESIGN.md) |
| See measured results, failures and limits | [02_VALIDATION_REPORT.md](02_VALIDATION_REPORT.md) |
| Take over development | [03_TAKEOVER_GUIDE.md](03_TAKEOVER_GUIDE.md) |
| Test the assigned team's app | [redteam/01_FIELD_GUIDE.md](redteam/01_FIELD_GUIDE.md) |
| Inspect an actual exported review | [validation/example_review.pdf](validation/example_review.pdf) |
| Understand the arithmetic and matching rules | [docs/RECONCILIATION.md](docs/RECONCILIATION.md) |
| Configure a model or troubleshoot startup | [docs/OPERATIONS.md](docs/OPERATIONS.md) |

## Run it

Use Python 3.11 or later; the recorded validation used Python 3.12.16. Install Tesseract once:

- macOS: `brew install tesseract`
- Ubuntu / Debian / WSL: `sudo apt-get install tesseract-ocr tesseract-ocr-eng python3-venv`

Then, from this folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/doctor.py
python -m clawback.web.app
```

Open **http://127.0.0.1:8000**. On subsequent starts, `bash START_LOCAL.sh` also works. Windows users can use WSL, or activate the virtual environment with `.venv\Scripts\Activate.ps1` after installing Tesseract on PATH.

The six examples are fictional PDFs processed by the same document reader as uploads. Start with **A balance worth questioning**, then **Similar paperwork. Different visit.**, then **One detail needs confirming**. The first shows a $248 difference; the second withholds a comparison; the third asks a question before proceeding. Source highlights, corrections, the PDF packet and the approval gate are interactive.

## What is included

The app reads visible document pixels, matches the claim, checks ordinary explanations, reconciles the balance in integer cents, asks for missing information, and prepares a billing inquiry. It includes isolated OCR workers, bounded processing, session isolation, exact-draft approval, tests, frozen evaluation inputs, original evaluation results and a red-team field kit.

The headline is a **difference to explain**, not money recovered. Repeated services and arithmetic flags are not added together as savings. The app can withhold a result and explain what is missing.

## Validation at a glance

- **98 automated tests pass**, including 1,000 randomized arithmetic trials inside one test. These are not 1,000 independent billing cases.
- **15/16 internally authored document challenges pass** after a page-count parsing fix. All 11 cases that should withhold an amount do so. One low-resolution scan still needs a clearer copy.
- The first run was **14/16**, including one unsupported comparison. Both runs are preserved.
- The real SDK request/response contracts are tested against mock HTTP transports. **No live model calls were made.**

Read the validation report before quoting numbers. These results are not evidence of general performance on real patient bills.

## Tests and evaluation

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python -m ruff check clawback scripts tests
python scripts/evaluate.py --output validation/my_review_run.json
```

Evaluation outputs cannot overwrite an earlier run. The challenge PDFs and expected answers are already frozen; do not regenerate them to improve a result.

## Current boundaries

The supported comparison is one current, complete US-dollar bill with its matching final in-network insurance statement(s). Summary-only bills, unclear scans, conflicting identities, incomplete claims and unsupported currencies need more evidence. This release does not decide medical necessity, coding legality, contractual liability or eligibility for a legal dispute process. It does not estimate refunds from Medicare fee schedules.

External sending is sandboxed. Public deployment, the required recording and submission are not included. Model access, live model validation and genuinely independent document testing remain the main readiness checks before presenting this as a fully validated agent.
