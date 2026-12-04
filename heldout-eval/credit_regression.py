import sys, subprocess, re
sys.path.insert(0, sys.argv[1])  # folder that contains the clawback package
from datetime import date
from clawback.reader import from_visible
from clawback.ingest import IngestedDoc, OcrLine
from clawback.audit import audit
from clawback.domain import Answers
D="/home/claude/src/Clawback-v3/heldout-eval/run_A_original_labels/"
def txt(f): return [l for l in subprocess.run(["pdftotext","-layout",D+f,"-"],capture_output=True,text=True).stdout.splitlines() if l.strip()]
def doc(lines, i, pages=1):
    ol=[OcrLine(0, re.sub(r"\s{2,}","   ",l.strip()), (0,0,1,1), 95.0) for l in lines]
    return from_visible(IngestedDoc(str(i), f"d{i}.pdf", "pdf", pages, lines=ol, mean_conf=95.0))
bill, eob = txt("H02_commas_usdates_bill.pdf"), txt("H02_commas_usdates_eob.pdf")
def run(name, b):
    r = audit([doc(b,0), doc(eob,1)], Answers(), as_of=date(2026,12,3))
    print(f"--- {name}\n status={r.status}\n title={r.title}\n summary={r.summary}")
run("control (unchanged H02)", bill)
neg = [l.replace("$224.20","-$20.00") if "Amount due" in l else l for l in bill]
run("negative balance only", neg)
neg_missing = [l.replace("Page 1 of 1","Page 1 of 2") for l in neg]
run("negative balance + says 2 pages, 1 uploaded", neg_missing)
pos_missing = [l.replace("Page 1 of 1","Page 1 of 2") for l in bill]
run("normal balance + says 2 pages, 1 uploaded", pos_missing)
neg_conflict = neg + ["Amount due   -$35.00"]
run("negative balance + second, different amount due", neg_conflict)
# credit with a payments line, all checks passing
ok_credit = [l for l in bill]
ok_credit = [l.replace("$224.20","-$20.00") if "Amount due" in l else l for l in ok_credit]
run("negative balance, single page (all checks pass)", ok_credit)
