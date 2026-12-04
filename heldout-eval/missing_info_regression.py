"""Which reviews get a missing-info request, to whom, and that it never states an amount."""
import sys, subprocess, re
sys.path.insert(0, sys.argv[1])
from datetime import date
from clawback.reader import from_visible
from clawback.ingest import IngestedDoc, OcrLine
from clawback.audit import audit
from clawback.domain import Answers
C="/home/claude/src/Clawback-v3/original-project/validation/challenges/"
H="/home/claude/src/Clawback-v3/heldout-eval/run_A_original_labels/"
def txt(p): return [l for l in subprocess.run(["pdftotext","-layout",p,"-"],capture_output=True,text=True).stdout.splitlines() if l.strip()]
def doc(lines,i,pages=1): return from_visible(IngestedDoc(str(i),f"d{i}.pdf","pdf",pages,lines=[OcrLine(0,re.sub(r"\s{2,}","   ",l.strip()),(0,0,1,1),95.0) for l in lines],mean_conf=95.0))
def case(name, bill, eob, a=Answers(), want=None):
    docs=[d for d in [doc(bill,0) if bill else None, doc(eob,1) if eob else None] if d]
    r=audit(docs,a,as_of=date(2026,12,3))
    asks=[l[2:] for l in r.letter.splitlines() if l.startswith("- ")]
    money=bool(re.search(r"\$\s?\d", r.letter)) if r.amount is None else None
    ok = (want is None and not r.letter) if want=="none" or want is None else all(w in r.letter for w in want)
    if want=="none": ok = not r.letter
    print(f"{'PASS' if ok and not money else 'FAIL'} {name}\n     amount={r.amount} status={r.status} title={r.title!r}\n     to={r.recipient!r} asks={asks}{'  <-- STATES AN AMOUNT' if money else ''}")
    return ok and not money
B,E=txt(H+"H02_commas_usdates_bill.pdf"),txt(H+"H02_commas_usdates_eob.pdf")
res=[
 case("no bill uploaded (EOB only)", None, E, want=["To your insurance company","itemized bill"] and ["itemized bill for this visit"]),
 case("wrong patient (challenge 03)", txt(C+"03_wrong_patient_bill.pdf"), txt(C+"03_wrong_patient_eob.pdf"), want=["explanation of benefits for this exact visit","To your insurance company"]),
 case("claim pending (challenge 06)", txt(C+"06_pending_bill.pdf"), txt(C+"06_pending_eob.pdf"), want=["current status"]),
 case("bill missing a page (challenge 11)", txt(C+"11_missing_page_bill.pdf"), txt(C+"11_missing_page_eob.pdf"), want=["including every page"]),
 case("EOB missing a page", B, [l.replace("Page 1 of 1","Page 1 of 2") for l in E], want=["explanation of benefits, including every page","To your insurance company"]),
 case("bill shows two balances", B+["Amount due   $300.00"], E, want=["which amount on my bill is current"]),
 case("prior balance (challenge 12)", txt(C+"12_prior_balance_bill.pdf"), txt(C+"12_prior_balance_eob.pdf"), want=["earlier balance"]),
 case("bill total != rows (challenge 15)", txt(C+"15_bad_total_bill.pdf"), txt(C+"15_bad_total_eob.pdf"), want=["add up to the total charges"]),
 case("pending + bill missing page (two recipients)", [l.replace("Page 1 of 1","Page 1 of 2") for l in B], [l.replace("Claim status: Final","Claim status: Pending") for l in E], want=["To Northgate","To your insurance company","---"]),
 case("only user questions: payments unknown (H01)", txt(H+"H01_baseline_3lines_bill.pdf"), txt(H+"H01_baseline_3lines_eob.pdf"), want="none"),
 case("only user questions: same claim (challenge 08)", txt(C+"08_missing_identifier_bill.pdf"), txt(C+"08_missing_identifier_eob.pdf"), want="none"),
 case("other currency (challenge 16)", txt(C+"16_currency_bill.pdf"), txt(C+"16_currency_eob.pdf"), want="none"),
]
r=audit([doc(B,0),doc(E,1)],Answers(),as_of=date(2026,12,3)); print("amount case unchanged:", r.amount, r.letter.splitlines()[2][:90])
print(f"\n{sum(res)}/{len(res)} passed")
