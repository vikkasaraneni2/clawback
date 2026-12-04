"""Summary-box (label-above-value) and guided-fallback regression. Usage: python summary_box_regression.py <dir containing the clawback package>"""
import sys; sys.path.insert(0, sys.argv[1])
from datetime import date
from clawback.reader import from_visible
from clawback.ingest import IngestedDoc, OcrLine
from clawback.audit import audit
from clawback.domain import Answers
import re
def mk(lines,i,conf=95.0):
    ol=[OcrLine(0,re.sub(r"\s{2,}","   ",l.strip()),(0,k/100,1,(k+1)/100),conf) for k,l in enumerate(lines) if l.strip()]
    return from_visible(IngestedDoc(str(i),f"d{i}.pdf","pdf",1,lines=ol,mean_conf=conf))
A=dict(amounts_reviewed=True,final_eob=True,network="in",payments_confirmed=True,patient_paid=0)
def bill(due="300.00",claim="CLM12345",patient="Taylor Morgan"):
    return ["Riverside Medical Group","Itemized Statement","Statement date: 10/01/2026",f"Patient: {patient}","Account #: ACC789",f"Claim #: {claim}",
     "Date Code Desc Charge","09/23/2026 99213 Office visit 500.00","Total charges 500.00","Insurance paid 0.00",f"Amount due {due}"]
HEAD=lambda claim="CLM12345",patient="Taylor Morgan":["Aetna Explanation of Benefits","This is not a bill",f"Claim Number: {claim}",f"Member name: {patient}","Member ID: W123456789","Provider: Riverside Medical Group","Claim status: Processed","Statement date: 09/28/2026"]
def run(n,b,e,**kw):
    ans=Answers(**{**A,**kw})
    be,ee=mk(b,0),mk(e,1)
    r=audit([be,ee],ans,as_of=date(2026,12,3))
    print(f"\n[{n}] eob total={ee.total} resp={ee.responsibility} ins={ee.insurance_paid} | status={r.status} amount={r.amount}\n   title={r.title!r}\n   summary={r.summary[:230]!r}")
    for i in ee.issues: print("   issue:",i[:150])
    return r
boxA=["Amount Billed      Plan Discount      Paid by Plan      Amount You May Owe Provider","$500.00            $200.00            $0.00             $300.00"]
run("A box, bill correct (due 300)", bill(), HEAD()+boxA)
run("A box, bill overcharges (due 500)", bill("500.00"), HEAD()+boxA)
run("A box, wrong claim (SAFETY)", bill(claim="CLM999"), HEAD()+boxA)
run("A box, wrong patient (SAFETY)", bill(patient="Jordan Lee"), HEAD()+boxA)
run("B box w/ allowed reconciles", bill(), HEAD()+["Total Charges   Allowed Amount   Plan Paid   Your Responsibility","$500.00   $350.00   $50.00   $300.00"])
run("C misread: doesn't add up", bill(), HEAD()+["Total Charges   Allowed Amount   Plan Paid   Your Share","$500.00   $350.00   $50.00   $800.00"])
run("D horizontal same line", bill(), HEAD()+["Billed $500.00   Allowed $350.00   Plan paid $50.00   You owe $300.00"])
run("E stacked label   value", bill(), HEAD()+["Amount billed   $500.00","Plan paid   $200.00","What you owe   $300.00"])
run("F billed total != bill total", bill(), HEAD()+["Amount Billed   Paid by Plan   Amount You May Owe Provider","$450.00   $150.00   $300.00"])
G=HEAD()+["Thank you for being a member.","Summary 500.00 200.00 300.00"]
run("G unreadable -> guided fallback", bill(), G)
run("G + user types both numbers", bill(), G, corrections={"1:total":50000,"1:responsibility":30000})
run("G + user types only share", bill(), G, corrections={"1:responsibility":30000})
run("H itemized EOB unchanged", bill(), HEAD()+["Date of Service: 09/23/2026","Code Billed Allowed Plan Paid You Owe","09/23/2026 99213 500.00 350.00 50.00 300.00"])
run("C without amounts_reviewed", bill(), HEAD()+["Total Charges   Allowed Amount   Plan Paid   Your Share","$500.00   $350.00   $50.00   $800.00"], amounts_reviewed=False)
run("J uncountable columns (5 labels cells, 3 monies)", bill(), HEAD()+["Amount Billed   Plan Discount   Other   Paid by Plan   You Owe","$500.00   $0.00   $300.00"])
run("K conflicting share twice", bill(), HEAD()+["Amount billed   $500.00","What you owe   $300.00","Your share   $250.00"])
run("L unlabeled middle cols, count matches labels only", bill(), HEAD()+["Amount Billed   Paid by Plan   You Owe","Claim totals   $500.00   $200.00   $300.00"])
run("M deductible/copay cols", bill(), HEAD()+["Billed   Allowed   Deductible   Copay   Coinsurance   Plan Paid   Your Responsibility","$500.00   $350.00   $250.00   $30.00   $20.00   $50.00   $300.00"])
print("\n==== typed-number checks")
r=run("T1 typed, both printed on page", bill(), G, corrections={"1:total":50000,"1:responsibility":30000})
print("   assumptions:",[x for x in (r.reconciliation.assumptions if r.reconciliation else []) if "corrected" in x] if hasattr(r,"reconciliation") else "")
r=run("T2 typed share NOT on page (typo 310)", bill(), G, corrections={"1:total":50000,"1:responsibility":31000})
print("   questions:",[(q.key,q.detail[:90]) for q in r.questions])
r=run("T3 same, user re-confirms", bill(), G, corrections={"1:total":50000,"1:responsibility":31000}, typed_confirmed=True)
r=run("T4 typed share > total billed (hard stop even if confirmed)", bill(), G, corrections={"1:total":50000,"1:responsibility":80000}, typed_confirmed=True)
r=run("T5 bill correction not on page", bill(), HEAD()+boxA, corrections={"0:balance":12345})
print("   questions:",[q.key for q in r.questions])
print("\n==== single label above its amount")
run("S1 label line then amount line", bill(), HEAD()+["Total charges $500.00","Total patient responsibility","$300.00"])
run("S2 label then sentence with an amount (must NOT read)", bill(), HEAD()+["Total charges $500.00","Your responsibility","See page 2; a $25.00 fee may apply to late payments"])
run("S3 label, blank-ish line, amount two lines down (must NOT read)", bill(), HEAD()+["Total charges $500.00","Your responsibility","Thank you","$300.00"])
