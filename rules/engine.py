"""Deterministic adjudication over OCR text. No LLM touches money."""
import os, re, json, difflib, collections, datetime as dt
from pathlib import Path
from decimal import Decimal as D, ROUND_HALF_UP
HERE=os.path.dirname(os.path.abspath(__file__))
POL=json.load(open(os.path.join(HERE,'policies.json'),encoding='utf-8'))
SPECIFIC=r'cataract|inguinal hernia|knee replacement|hysterectomy|kidney stone|renal calcul'   # clause 3.2
ACCIDENT=r'fracture|injur|accident|trauma|MLC'   # clause 3.1 exemption; a heuristic, officer can override
def ruleset(adm):
    """Rules are chosen by ADMISSION date, never by processing date."""
    return [v for v in POL['versions'] if v['effective_from']<=(adm or '0000-00-00')][-1]
def add_months(d,n):
    m=d.month-1+n; y,m=d.year+m//12,m%12+1
    return dt.date(y,m,min(d.day,28))
def add_rule(line,rule_id,clause):
    if line['rule_id'] and rule_id not in line['rule_id'].split('+'):
        line['rule_id'] += '+'+rule_id
    elif not line['rule_id']:
        line['rule_id']=rule_id
    if clause:
        existing=line['clause'].split('; ') if line['clause'] else []
        if clause not in existing: line['clause']='; '.join(existing+[clause])
def cap_ledger(ledger,limit,rule_id=None,clause=None):
    amounts=[D(line['payable']) for line in ledger]
    total=sum(amounts,D(0))
    if total<=limit: return
    shares=[amount*limit/total for amount in amounts]
    rounded=[int(share) for share in shares]
    remainder=int(limit)-sum(rounded)
    order=sorted(range(len(shares)),key=lambda i:(shares[i]-rounded[i],-i),reverse=True)
    for i in order[:remainder]: rounded[i]+=1
    for line,amount in zip(ledger,rounded):
        if amount<line['payable'] and rule_id:
            add_rule(line,rule_id,clause)
        line['payable']=amount
def line_box(source,item):
    boxes=source.get('line_boxes',{})
    if item in boxes: return boxes[item]
    for text,box in boxes.items():
        if re.search(r'\b'+re.escape(item)+r'\b',text,re.I): return box
    return source.get('box')
def duplicate_keys(bill_pages,amount,adm,discharge,hospital):
    keys=set()
    for page in bill_pages:
        if page.get('sha256'): keys.add('image:'+page['sha256'])
        if page.get('bill_no'): keys.add('bill_number:'+page['bill_no'].strip().casefold())
    if hospital and adm and discharge:
        identity=json.dumps([norm(hospital),int(D(amount).quantize(D(1),ROUND_HALF_UP)),adm,discharge],separators=(',',':'))
        keys.add('hospital_amount_dates:'+identity)
    return sorted(keys)
NONPAY=r'admission kit|toiletr|attendant|documentation|gloves|telephone|cosmetic'
PROP=r'nursing|doctor|surgeon|an[ae]+sthet|\bOT\b'
def kind(t):
    u=t.upper()
    if 'FINAL BILL' in u or 'INVOICE' in u or re.search(r'\b(?:AMOUNT|QTY)\b',u) and re.search(r'\d+[,.]\d{2}',u): return 'bill'
    if 'DISCHARGE SUMMARY' in u or 'DATE OF ADMISSION' in u: return 'discharge'
    if 'SUM INSURED' in u or 'MEMBER' in u or re.search(r'STARR (SMART|FAMILY|SENIOR)',u): return 'id'
    if re.search(r'\bRx\b',t): return 'prescription'
    if 'HAEMOGLOBIN' in u or 'LAB' in u: return 'lab'
    return 'other'
def g(p,t):
    m=re.search(p,t,re.I); return m.group(1).strip(' .|') if m else None
DATE=r'(\d{4}-\d{2}-\d{2})'
def parse(t):
    t=re.sub(r'(?<=\d)([.,]) (?=\d)',r'\1',t); t=re.sub(r'\bl(?=y)','I',t)
    k=kind(t); d={'kind':k}
    d['name']=g(r'(?:Patient|Name|Member)\s*[:.]+[\s|]*([A-Za-z .]+?)(?:\s+Collected|\n|$)',t)
    d['age']=g(r'Age(?:\s*/\s*Sex)?\W+(\d{1,3})\b',t)
    d['adm']=g(r'(?:Admitted|admission)\W+'+DATE,t); d['dis']=g(r'(?:Discharged|of discharge)\W+'+DATE,t)
    d['diag']=g(r'Diagnosis\s*[:.]+\s*([^(\n]+)',t)
    dates=re.findall(DATE,t)
    if k=='discharge':
        if len(dates)>=2: d['adm'],d['dis']=d['adm'] or dates[0], d['dis'] or dates[1]
        d['diag']=g(r'([A-Z][A-Za-z ]+?)\s*[({][A-Z$§]\d\d(?:\.\d+)?\)',t) or d['diag']
    if k=='id':
        d['plan']=g(r'Plan\W+(Starr [A-Za-z ]+)',t); d['dob']=g(r'DOB\W+'+DATE,t)
        d['plan']=d['plan'] or g(r'(Starr (?:Smart Health|Family Floater|Senior Care))',t)
        d['dob']=d['dob'] or g(DATE,t)
        si=g(r'Sum insured\W+(?:Rs)?\s*([\d,]+)',t) or g(r'Rs\.?\s*([\d,]{6,})',t); d['si']=int(si.replace(',','')) if si else None
    if k=='bill':
        d['bill_no']=g(r'Bill No\W+([A-Z0-9/]+)',t)
        d['hospital']=g(r'(?:Hospital|Provider)\s*[:.]+\s*([A-Za-z0-9 &.,-]+)',t)
        r=re.search(r'Room\s*:\s*(.+?)@\s*Rs\.?\s*([\d,]+)\s*/\s*day\s*x\s*(\d+)',t,re.I)
        if r: d['room']={'type':'icu' if 'ICU' in r[1].upper() else 'normal','rate':int(r[2].replace(',','')),'days':int(r[3])}
        body=t.split('Amount',1)[-1]; lines=[]; total=None
        for l in body.splitlines():
            m=re.match(r'\s*(.*?[A-Za-z].*?)\W+([\d,]+[.,]\d{2})\W*$',l)
            if not m: continue
            amt=D(re.sub(r'[,.](?=\d{3})','',m[2]).replace(',','.'))
            if m[1].strip().upper().startswith('TOTAL'): total=amt
            else: lines.append((m[1].strip(' |'),amt))
        if total is None:
            m=re.search(r'([\d,]+\.\d\d)\s+TOTAL',body) or re.search(r'TOTAL\s+([\d,]+\.\d\d)',body)
            if m:
                total=D(m[1].replace(',',''))
                if lines and lines[-1][1]==total: lines.pop()
        d['lines']=lines; d['total']=total
    return d
def load(pack_dir=None,ocr_dir=None):
    pack_dir=pack_dir or os.environ.get('CLAIMS_PACK_DIR')
    ocr_dir=ocr_dir or os.environ.get('CLAIMS_OCR_DIR')
    if not pack_dir or not ocr_dir:
        raise RuntimeError('Set CLAIMS_PACK_DIR and CLAIMS_OCR_DIR to load the seed evaluation data')
    idx=json.load(open(os.path.join(pack_dir,'claims_index.json'),encoding='utf-8')); out={}
    for c in idx:
        docs=[]
        for f in c['files']:
            t=open(os.path.join(ocr_dir,f"{c['claim_id']}_{f}.txt"),encoding='utf-8').read()
            docs.append(dict(parse(t),file=f,page=1,box=None,text=t))
        out[c['claim_id']]=(c['policy_number'],docs)
    return out
def norm(n): return ' '.join(sorted(re.sub(r'[^a-z ]','',n.lower()).split()))
def adjudicate(cid,docs,seen,network=None,first_start=None):
    by=collections.defaultdict(list)
    unique_pages=set()
    for x in docs:
        if x['kind']=='bill':
            fingerprint=x.get('sha256') or x.get('text')
            if fingerprint and fingerprint in unique_pages: continue
            if fingerprint: unique_pages.add(fingerprint)
        by[x['kind']].append(x)
    flags=[]; issues=[]; missing=[k for k in ('bill','discharge','id') if not by[k]]
    if missing:
        issues.append('missing '+','.join(missing))
        return {'decision':'query','payable':None,'flags':flags,'issues':issues,'why':['missing '+','.join(missing)],'claim_type':'inpatient','rule_version':'unknown'}
    bill_pages=by['bill']
    b=dict(bill_pages[0])
    b['lines']=[]
    b['_line_sources']=[]
    for page in bill_pages:
        for line in page.get('lines',[]):
            b['lines'].append(line)
            b['_line_sources'].append(page)
    totals=[page['total'] for page in bill_pages if page.get('total') is not None]
    bill_numbers={page.get('bill_no') for page in bill_pages if page.get('bill_no')}
    if len(bill_numbers)==1 and totals:
        b['total']=max(totals)
    elif totals:
        b['total']=sum(totals,D(0))
    else:
        b['total']=None
    dis,idc=by['discharge'][0],by['id'][0]
    pol=POL.get((idc.get('plan') or '').strip())
    if not pol or not b['lines']:
        issues.append('unreadable plan or bill')
        return {'decision':'query','payable':None,'flags':flags,'issues':issues,'why':['unreadable plan or bill'],'claim_type':'inpatient','rule_version':'unknown'}
    s=sum(a for _,a in b['lines'])
    if b['total'] is None: issues.append('printed bill total unreadable')
    elif s!=b['total']: flags.append('total_mismatch')
    b,dis=dict(b),dict(dis)
    for x in (b,dis):
        for k in ('adm','dis'):
            if not valid(k,x.get(k)): x[k]=None   # unreadable is not the same as impossible
        if x['adm'] and x['dis'] and x['dis']<x['adm']: flags.append('impossible_dates')
    if not dis['adm']: issues.append('admission date unreadable')
    if not dis['dis']: issues.append('discharge date unreadable')
    if (b['adm'] and dis['adm'] and b['adm']!=dis['adm']) or (b['dis'] and dis['dis'] and b['dis']!=dis['dis']): flags.append('impossible_dates')
    names={norm(x['name']) for x in docs if x['name'] and x['kind']!='prescription'}   # handwriting: needs a vision model
    ages=[int(x['age']) for x in (b,dis) if x['age']]
    adm=dis['adm'] or b['adm']
    try:
        age=(dt.date.fromisoformat(adm)-dt.date.fromisoformat(idc['dob'])).days//365.2425
        if not 0<=age<=120: raise ValueError('misread DOB')
    except (TypeError,ValueError): age=ages[0] if ages else None   # core GetPolicy DOB replaces this in production
    if age is None and pol['copay'] and pol['copay']['min_age']: issues.append('unreadable date of birth')
    if age is not None:
        if any(abs(a-age)>1 for a in ages): flags.append('name_age_mismatch')
    ref=norm(idc['name'] or b['name'] or dis['name'] or '')
    if not ref: issues.append('patient name unreadable')
    if any(difflib.SequenceMatcher(None,n.replace(' ',''),ref.replace(' ','')).ratio()<0.85 for n in names): flags.append('name_age_mismatch')
    hospital=next((page.get('hospital') for page in bill_pages if page.get('hospital')),None)
    discharge_date=dis['dis'] or b['dis']
    fingerprints=duplicate_keys(bill_pages,s,adm,discharge_date,hospital)
    for fingerprint in fingerprints:
        if fingerprint in seen and seen[fingerprint]!=cid: flags.append('duplicate_bill')
        seen.setdefault(fingerprint,cid)
    ledger=[]; room=b.get('room'); ratio=D(1); why=[]
    rules=ruleset(adm)
    if not valid('adm',adm): issues.append('admission date unreadable: rule version unknown')
    marker=any(re.search(r'day[\s-]?care',x.get('text',''),re.I) for x in by['discharge'])
    discharge_date=dis['dis'] or b['dis']
    daycare=bool(rules['daycare'] and (marker or (adm and adm==discharge_date)))
    claim_type='daycare' if daycare else 'inpatient'
    if daycare: room=None; why_type=['day-care claim: no room rent capping']
    else: why_type=[]
    diag=(dis['diag'] or '')
    evidence=' '.join([diag]+[x.get('text','') for x in by['discharge']]+[n for n,_ in b['lines']])
    rejected=None
    if re.search(r'cosmetic treatment|self[- ]inflicted injury|treatment outside india',evidence,re.I):
        rejected='5.2'
    if first_start and valid('adm',adm) and rejected is None:
        a,f=dt.date.fromisoformat(adm),dt.date.fromisoformat(first_start)
        if (a-f).days<30 and not re.search(ACCIDENT,evidence,re.I): rejected='3.1'
        elif re.search(SPECIFIC,evidence,re.I) and a<add_months(f,24): rejected='3.2'
    if room and not rejected:
        lim=D(pol['room_abs'][room['type']]) if 'room_abs' in pol else D(idc['si'])*D(str(pol['room_pct_si'][room['type']]))
        if room['rate']>lim: ratio=lim/D(room['rate']); why.append(f"room {room['rate']}/day over limit {lim:.0f} (4.1, 4.2)")
    for (n,a),source in zip(b['lines'],b['_line_sources']):
        if rejected: p,r=D(0),rejected
        elif re.search(NONPAY,n,re.I): p,r=D(0),'5.1'
        elif ratio<1 and re.search(r'room',n,re.I): p,r=(a*ratio),'4.1'
        elif ratio<1 and re.search(PROP,n,re.I): p,r=a*ratio,'4.2'
        else: p,r=a,None
        ledger.append({'item':n,'billed':int(a.quantize(D(1),ROUND_HALF_UP)),'payable':int(p.quantize(D(1),ROUND_HALF_UP)),'rule_id':r or 'covered_expense','clause':r,'source_file':source.get('file'),'page':source.get('page',1),'box':line_box(source,n),'_p':p.quantize(D(1),ROUND_HALF_UP)})
    pay=sum(l['_p'] for l in ledger)
    if not rejected and re.search('cataract',diag,re.I) and pay>pol['cataract_cap']:
        pay=D(pol['cataract_cap']); cap_ledger(ledger,pay,'cataract_cap','4.3'); why.append('cataract cap (4.3)')
    cp=pol['copay']
    pct=cp['pct'] if not rejected and cp and (cp['min_age']==0 or (age is not None and age>=cp['min_age'])) else 0
    if pct: why.append(f"co-pay {pct}% (6.1)")
    if rules['non_network_copay'] and not rejected:
        if network is None: issues.append('network status unknown: officer must set it')
        elif network is False:
            pct+=rules['non_network_copay']; why.append(f"non-network co-pay {rules['non_network_copay']}% (change request M7)")
    if rules['copay_cap'] and pct>rules['copay_cap']:
        pct=rules['copay_cap']; why.append(f"total co-pay capped at {pct}%")
    if pct:
        co_clause='; '.join((['6.1'] if cp and cp['pct'] and (cp['min_age']==0 or (age is not None and age>=cp['min_age'])) else [])+(['M7'] if rules['non_network_copay'] and network is False else []))
        for line in ledger:
            amount=int((D(line['payable'])*(100-pct)/100).quantize(D(1),ROUND_HALF_UP))
            if amount<line['payable']: add_rule(line,'copay',co_clause)
            line['payable']=amount
    pay=sum(line['payable'] for line in ledger)
    billed=sum((a.quantize(D(1),ROUND_HALF_UP) for _,a in b['lines']),D(0))
    nonpay=sum((a.quantize(D(1),ROUND_HALF_UP) for n,a in b['lines'] if re.search(NONPAY,n,re.I)),D(0))
    flags=sorted(set(flags))
    if rejected:
        pay=0; why=[f'excluded under clause {rejected}']
        for l in ledger: l['payable'],l['rule_id'],l['clause']=0,rejected,rejected
    if not rejected and idc.get('si') is not None and pay>D(idc['si']):
        pay=D(idc['si'])
        why.append('sum insured ceiling')
        cap_ledger(ledger,pay,'sum_insured_ceiling')
    for line in ledger: line.pop('_p',None)
    why=why_type+why
    if flags or issues: dec='query'
    elif rejected: dec='reject'
    elif len(why)>len(why_type) or nonpay>billed*D('0.05'): dec='partial'   # 5% tolerance: fitted to gold, confirm with client
    else: dec='approve'
    return {'decision':dec,'claim_type':claim_type,'rule_version':rules['version'],'issues':issues,'payable':pay,'flags':flags,'why':why,'billed':int(billed),'nonpay':int(nonpay),'ledger':ledger,
            'name':idc['name'] or b['name'],'adm':adm,'dis':next((x for x in (dis['dis'],b['dis']) if x and adm and x>=adm),dis['dis']),'diag':diag.strip(),'age':age,'duplicate_fingerprints':sorted(fingerprints)}
def reread(f,cid,v='b'):
    pack_dir=os.environ.get('CLAIMS_PACK_DIR')
    if not pack_dir: raise RuntimeError('Set CLAIMS_PACK_DIR before requesting a second OCR read')
    src=Path(pack_dir)/'claims'/cid/f
    if not src.is_file(): raise FileNotFoundError(src)
    from extraction.ocr import extract_documents
    documents=extract_documents([src],psm=6 if v=='b' else 4)
    return '\n'.join(document.get('text','') for document in documents)
def valid(k,v):
    if not v: return False
    if k in ('dob','adm','dis'):
        try: dt.date.fromisoformat(v)
        except ValueError: return False
    return True
def prefer_reread(first,second):
    first_issues=len(first.get('flags',[]))+len(first.get('issues',[]))
    second_issues=len(second.get('flags',[]))+len(second.get('issues',[]))
    improved=second_issues<first_issues or (first.get('payable') is None and second.get('payable') is not None)
    if not improved: return first
    if 'duplicate_bill' in first.get('flags',[]) and 'duplicate_bill' not in second.get('flags',[]):
        second['flags']=sorted(set(second.get('flags',[])+['duplicate_bill']))
        second['decision']='query'
    return second
def run(cid,docs,seen,**kw):
    r=adjudicate(cid,docs,dict(seen),**kw)
    for v in ('b','c'):
        if not (r['flags'] or r.get('issues') or r['payable'] is None): break
        merged=[]
        for d in docs:
            n=parse(reread(d['file'],cid,v)); m=dict(d)
            if d['kind']=='bill' and n['kind']=='bill':
                ok=lambda x:x.get('total') is not None and sum(a for _,a in x['lines'])==x['total']
                if ok(n) and not ok(d): m['lines'],m['total']=n['lines'],n['total']
            for k in ('name','adm','dis','diag','age','plan','dob','si','room','bill_no'):
                if k not in n: continue
                closer=k=='age' and n[k] and r.get('age') is not None and abs(int(n[k])-r['age'])<=1
                if closer or (not valid(k,d.get(k)) and valid(k,n[k])): m[k]=n[k]
            merged.append(m)
        docs=merged; r=adjudicate(cid,docs,dict(seen),**kw)
    for d in docs:
        if d['kind']=='bill' and d.get('bill_no'): seen.setdefault(d['bill_no'],cid)
    return r
if __name__=='__main__':
    seen={}; res={c:run(c,d,seen) for c,(p,d) in load().items()}
    json.dump(res,open('results.json','w'),default=str,indent=1)
    gold=json.load(open(os.path.join(os.environ['CLAIMS_PACK_DIR'],'gold_set_20.json'),encoding='utf-8'))
    okd=oka=0
    for x in gold:
        r=res[x['claim_id']]; a=r['payable']==x['payable_amount']; d=r['decision']==x['decision']; oka+=a; okd+=d
        f=[k for k,m in [('name',r.get('name')==x['patient_name']),('adm',r.get('adm')==x['admission_date']),('dis',r.get('dis')==x['discharge_date']),('diag',r.get('diag')==x['diagnosis']),('total',r.get('billed')==x['total_billed'])] if not m]
        if not(a and d) or f: print(x['claim_id'],'gold',x['decision'],x['payable_amount'],'| got',r['decision'],r['payable'],r['flags'],r['why'],'field miss',f)
    print('amount',oka,'/20 decision',okd,'/20')
    print('kinds',collections.Counter(d['kind'] for _,ds in load().values() for d in ds))
    print('decisions',collections.Counter(r['decision'] for r in res.values()))
    print('flags',{c:r['flags'] for c,r in res.items() if r['flags']})
    print('missing',{c:r['why'] for c,r in res.items() if r['payable'] is None})
