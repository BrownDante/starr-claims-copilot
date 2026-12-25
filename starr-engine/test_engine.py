import json
from engine import *
def test_gold():
    L=load(); seen={}; res={c:run(c,d,seen) for c,(p,d) in L.items()}
    gold=json.load(open('/home/claude/pack/gold_set_20.json'))
    assert all(res[g['claim_id']]['payable']==g['payable_amount'] for g in gold)
def test_ledger_adds_up_without_caps():
    for r in json.load(open('results.json')).values():
        if r.get('ledger') and not any('cap' in w or 'co-pay' in w for w in r['why']):
            assert sum(l['payable'] for l in r['ledger'])==r['payable']
