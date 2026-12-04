import sys, subprocess, re
sys.path.insert(0, sys.argv[1])
from datetime import date
from clawback.reader import from_visible
from clawback.ingest import IngestedDoc, OcrLine
from clawback.audit import audit
from clawback.domain import Answers
D="/home/claude/src/Clawback-v3/heldout-eval/run_A_original_labels/"
def txt(f): return [l for l in subprocess.run(["pdftotext","-layout",D+f,"-"],capture_output=True,text=True).stdout.splitlines() if l.strip()]
def doc(lines,i): return from_visible(IngestedDoc(str(i),f"d{i}.pdf","pdf",1,lines=[OcrLine(0,re.sub(r"\s{2,}","   ",l.strip()),(0,0,1,1),95.0) for l in lines],mean_conf=95.0))
docs=[doc(txt("H01_baseline_3lines_bill.pdf"),0), doc(txt("H01_baseline_3lines_eob.pdf"),1)]
def show(name,a):
    r=audit(docs,a,as_of=date(2026,12,3))
    shown=[x["value"] for x in r.documents[0]["readings"] if x["field"]=="patient_paid"][0]
    used=r.reconciliation.patient_paid if r.reconciliation else None
    print(f"{name}: editor shows {shown} | calculation uses {used} | difference {r.amount} | {r.title}")
show("no answer", Answers())
show("answered $20", Answers(payments_confirmed=True, patient_paid=2000))
show("answered $20, then editor $30", Answers(payments_confirmed=True, patient_paid=2000, corrections={"0:patient_paid":3000}))
show("editor $30 only", Answers(corrections={"0:patient_paid":3000}))
# what the page now sends after an editor edit of the payment
show("page: answered $20, editor $30 (answer synced)", Answers(payments_confirmed=True, patient_paid=3000, corrections={"0:patient_paid":3000}))
show("page: editor $30, then re-check again unchanged", Answers(payments_confirmed=True, patient_paid=3000, corrections={"0:patient_paid":3000}))
show("page: editor $30, then question answered $25 (stale edit cleared)", Answers(payments_confirmed=True, patient_paid=2500, corrections={}))
show("answer bigger than patient share ($500)", Answers(payments_confirmed=True, patient_paid=50000))
show("editor bigger than patient share ($500)", Answers(corrections={"0:patient_paid":50000}))
