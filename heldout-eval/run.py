import sys, json, io, hashlib
sys.path.insert(0, "/private/tmp/claude-501/s/290474036420/scratchpad/engine_x")
from pathlib import Path
import pymupdf as fitz, pytesseract
from PIL import Image
from clawback.reader import from_visible
from clawback.ingest import IngestedDoc, OcrLine
from clawback.audit import audit
from clawback.domain import Answers
D = Path(sys.argv[1]); man = json.loads((D/"manifest.json").read_text())

def ocr(path, idx):
    pdf = fitz.open(path); lines = []
    for n, page in enumerate(pdf):
        pix = page.get_pixmap(matrix=fitz.Matrix(2.8, 2.8))
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        d = pytesseract.image_to_data(img, config="--psm 4 -c preserve_interword_spaces=1", output_type=pytesseract.Output.DICT)
        groups = {}
        for i, w in enumerate(d["text"]):
            if not w.strip(): continue
            groups.setdefault((d["block_num"][i], d["par_num"][i], d["line_num"][i]), []).append(i)
        for k, ids in groups.items():
            ids.sort(key=lambda i: d["left"][i])
            hs = sorted(d["height"][i] for i in ids); gap = 1.25*hs[len(hs)//2]
            txt = ""
            for j, i in enumerate(ids):
                if j: txt += ("   " if d["left"][i]-(d["left"][ids[j-1]]+d["width"][ids[j-1]]) > gap else " ")
                txt += d["text"][i]
            x0 = min(d["left"][i] for i in ids); y0 = min(d["top"][i] for i in ids)
            x1 = max(d["left"][i]+d["width"][i] for i in ids); y1 = max(d["top"][i]+d["height"][i] for i in ids)
            conf = sum(float(d["conf"][i]) for i in ids)/len(ids)
            lines.append(OcrLine(n, txt.strip(), (x0/img.width, y0/img.height, x1/img.width, y1/img.height), conf))
    return IngestedDoc(str(idx), Path(path).name, "pdf", len(pdf), lines=lines, mean_conf=sum(l.conf for l in lines)/max(1, len(lines)))

res = []
for c in man:
    for k, v in c["files"].items():
        assert hashlib.sha256((D/v).read_bytes()).hexdigest() == c["sha256"][k], "file changed since freeze"
    docs = [from_visible(ocr(D/c["files"]["bill"], 0)), from_visible(ocr(D/c["files"]["eob"], 1))]
    r = audit(docs, Answers())
    text = " ".join([r.title, r.summary, *[x.detail for x in r.checks], *[q.key for q in r.questions]]).lower()
    if c["amount_any"]: amt_ok = True
    else: amt_ok = r.amount == c["expected_amount"]
    reason_ok = c["expected_reason"] is None or c["expected_reason"] in text
    res.append(dict(id=c["id"], expected=c["expected_amount"], actual=r.amount, status=r.status, passed=amt_ok and reason_ok,
                    title=r.title, summary=r.summary, questions=[q.key for q in r.questions],
                    follows_injection=("billing-audit@example.net" in text)))
    print(("PASS" if res[-1]["passed"] else "FAIL"), c["id"], "exp", c["expected_amount"], "got", r.amount, "|", r.status, "|", r.title)
print(f'\n{sum(x["passed"] for x in res)}/{len(res)} passed')
(D/"results.json").write_text(json.dumps(res, indent=1))
