"""Change request M7. Runs without the claims pack: python3 test_change.py (or pytest)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from rules import engine as E

def claim(plan='Starr Smart Health', adm='2027-02-10', dis='2027-02-13', dob='1990-01-01', si='500,000',
          rate=4000, lines=(('Room rent',12000),('Pharmacy',8000)), diag='Pneumonia (J18.9)', note=''):
    age=int(adm[:4])-int(dob[:4]); days=max(1,int(dis[-2:])-int(adm[-2:]))
    head=f"Patient: Asha Rao\nAge: {age} years\n"
    body='\n'.join(f"{n} {a:,}.00" for n,a in lines)
    texts=[
      f"FINAL BILL\nBill No: T/{adm}/{plan[6]}\n{head}Admitted: {adm}\nDischarged: {dis}\nRoom: Single @ Rs {rate:,}/day x {days}\nAmount (Rs)\n{body}\nTOTAL {sum(a for _,a in lines):,}.00\n",
      f"DISCHARGE SUMMARY\nName: Asha Rao\nAge: {age} years\nDate of admission: {adm}\nDate of discharge: {dis}\nDiagnosis: {diag}\n{note}\n",
      f"STARR HEALTH INSURANCE\nMember: Asha Rao\nPlan: {plan}\nDOB: {dob}\nSum insured: Rs {si}\n"]
    return [dict(E.parse(t),text=t,file=f'd{i}') for i,t in enumerate(texts)]

CAT=(('Surgeon fees',40000),('Implants',20000))
# name, claim kwargs, call kwargs, expected payable, claim_type, decision
CASES=[
 ('day-care by wording: no room cap', dict(dis='2027-02-11',rate=9000,lines=(('Room rent',9000),('Nursing charges',1000)),note='Day care procedure.'), dict(network=True), 10000,'daycare','approve'),
 ('day-care by same date, cataract cap', dict(dis='2027-02-10',diag='Cataract (H25.9)',lines=CAT), dict(network=True), 40000,'daycare','partial'),
 ('non-network 15%', dict(), dict(network=False), 17000,'inpatient','partial'),
 ('senior non-network capped at 30%', dict(plan='Starr Senior Care',dob='1955-01-01',lines=(('Room rent',12000),('Pharmacy',38000))), dict(network=False), 35000,'inpatient','partial'),
 ('smart 61+ non-network 25%', dict(dob='1960-01-01'), dict(network=False), 15000,'inpatient','partial'),
 ('day-care and non-network', dict(dis='2027-02-10',diag='Cataract (H25.9)',lines=CAT), dict(network=False), 34000,'daycare','partial'),
 ('31 Dec 2026 keeps old rules', dict(adm='2026-12-31',dis='2026-12-31'), dict(network=False), 20000,'inpatient','approve'),
 ('1 Jan 2027 uses new rules', dict(adm='2027-01-01',dis='2027-01-01'), dict(network=False), 17000,'daycare','partial'),
 ('network unknown goes to officer', dict(), dict(), 20000,'inpatient','query'),
 ('waiting period applies to day-care', dict(dis='2027-02-10',diag='Cataract (H25.9)',lines=CAT), dict(network=True,first_start='2026-01-01'), 0,'daycare','reject'),
]

def evaluate(mod, pass_args=True):
    out=[]
    for name,ck,kw,pay,typ,dec in CASES:
        r=mod.adjudicate('T',claim(**ck),{},**(kw if pass_args else {}))
        out.append((name,r['payable']==pay,r.get('claim_type','inpatient')==typ,r['decision']==dec,r['payable'],pay))
    return out

def test_change_request():
    bad=[x for x in evaluate(E) if not all(x[1:4])]
    assert not bad, bad

if __name__=='__main__':
    res=evaluate(E)
    for x in res: print('PASS' if all(x[1:4]) else 'FAIL', x[0], x[4], 'expected', x[5])
    n=len(res); print(f"after: amount {sum(x[1] for x in res)}/{n}, claim_type {sum(x[2] for x in res)}/{n}, decision {sum(x[3] for x in res)}/{n}")
