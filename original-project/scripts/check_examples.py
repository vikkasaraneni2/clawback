from pathlib import Path
import sys, json, time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clawback.config import load_settings
from clawback.reader import read_document
from clawback.audit import audit
from datetime import date

p = Path(__file__).resolve().parents[1]
s = load_settings()
results = []
for example in json.loads((p / "samples/manifest.json").read_text()):
    docs = []
    t = time.monotonic()
    for i, name in enumerate(example["files"]):
        doc, visible = read_document((p / "samples" / name).read_bytes(), name, s, "doc" + str(i))
        docs.append(doc)
        print(
            name,
            doc.kind,
            doc.identity.model_dump(),
            len(doc.lines),
            doc.total,
            doc.balance,
            doc.responsibility,
            doc.status,
            doc.issues,
            flush=True,
        )
    r = audit(docs, as_of=date(2026, 12, 3))
    print(example["id"], r.status, r.amount, r.summary, flush=True)
    results.append(
        {
            "id": example["id"],
            "documents": [d.model_dump(mode="json") for d in docs],
            "report": r.model_dump(mode="json"),
            "elapsed_s": round(time.monotonic() - t, 3),
        }
    )
(p / "validation/examples_actual.json").write_text(json.dumps(results, indent=2))
