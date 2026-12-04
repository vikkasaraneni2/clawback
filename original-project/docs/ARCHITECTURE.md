# Architecture

Clawback separates document facts, business rules, orchestration and external effects. A model can choose an available tool or question. It cannot author a financial finding, edit the source facts, choose an arbitrary destination or approve an action.

```mermaid
flowchart TD
  Files[Uploaded files] --> Reader[Isolated document reader]
  Reader --> Facts[Typed facts and source locations]
  Facts --> Rules[Matching and reconciliation]
  Rules --> Review[Review and draft]
  Review --> Gate[Exact-draft approval]
  Gate --> Outbox[Sandbox outbox]
  Planner[Optional model planner] --> Tools[Bounded tool dispatcher]
  Tools --> Reader
  Tools --> Rules
  Rules -->|Workflow status only| Planner
```

## Document processing

Upload validation checks bytes, supported signatures and page or image dimensions. PDFs are rendered to visible pixels. Tesseract reads those pixels; invisible text and PDF metadata are never used as instructions. Some suspicious content can be reported as a warning, but the warning detector is not the security boundary. The model is not given the document text in the first place.

The parser recognizes token patterns and explicit table headings. The reader converts its output into `Document` records, retains source bounding boxes and records uncertain readings or incomplete documents. Actual document reading runs in a spawned process, with a timeout and termination path. Supported limits are listed in `OPERATIONS.md`.

A correct OCR transcription does not establish that a document is genuine. The application does not authenticate insurers, providers or uploaded records.

## Business logic

`identity.py` checks identifiers and service groups before `audit.py` can produce a whole-claim amount. The audit also checks document completeness, claim processing, network status, dates and payments. A failed prerequisite produces questions or a blocked comparison. A valid comparison produces exact integer arithmetic and references to the fields used.

The same audit is used by the local and model-guided workflows. No endpoint accepts a client-supplied report or financial finding. Manual corrections pass through typed field validation and are recorded as user changes.

## The agent loop

The model-facing tools are:

| Tool | Effect | Output exposed to the model |
|---|---|---|
| `inspect_documents` | Read and assemble document facts | Counts, document kinds, whether readings need review |
| `reconcile_documents` | Match, check and calculate | Review status, whether a difference exists, applicable question keys, review-item count |
| `select_question` | Prioritize an existing question | Selected enumerated key |
| `prepare_request` | Prepare a server-generated draft | Whether a draft exists; never a sending result |
| `finish_review` | Finish after required steps | Completion status |

The server rejects unknown tools, unexpected arguments, invalid order and unnecessary repeated completed steps. The model's prose is ignored. A missing provider or an incomplete provider run uses the local sequence, and the interface labels which path ran. Finishing through fallback is not counted as successful live agent completion in the optional live validation script.

## Sessions and revisions

A cryptographically random, HttpOnly, SameSite cookie identifies an in-memory session. Document, page and export routes resolve records through that session. A document identifier is not a global lookup key.

The review revision changes after an upload, answer or correction. A correction batch is staged on copies and committed only if every change validates. Updating a review removes its previous draft and outbox entry. Approval requires the current revision and the hash of the exact recipient and text displayed. The signed token also binds session, draft, nonce and expiry; it is single-use.

`Review.fingerprint()` identifies the reviewed facts, answers and revision. It supports debugging and comparison; it is not an authenticity certificate or a signature from the insurer.

## Interface and exports

The frontend uses ordinary HTML, CSS and JavaScript, with no build step, remote fonts, analytics or CDN scripts. Document-derived strings enter the page through text nodes. Source highlights are drawn over a local page image. The source viewer distinguishes a user-corrected value from the original OCR reading.

The PDF packet is readable without the application. The JSON record is the detailed audit artifact: facts, source locations, answers, edits, execution mode and fingerprint. Neither export is a legal determination or proof of money recovered.

## Deliberate tradeoffs

Exact record matching is conservative. It can reject a valid claim after an OCR error, a missing code or a different provider-name representation. This is a visible limitation, not a reason to add fuzzy matching without validation. The current design favors withholding an unsupported amount over inventing one.

In-memory sessions make deletion and a local demo straightforward, but require a single application process. The sample container is a starting point for deployment work; production storage, independent isolation testing and real-world document coverage are outside the validated scope.
