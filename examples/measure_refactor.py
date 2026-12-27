"""Evaluate only synthetic code shipped in this demo. No target-project code is executed."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import os
import subprocess
sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from hotspot_demo import fixture, HEALTH

AFTER='''def calculate_charge_cents(price_cents, *, is_member, expedited):
    if price_cents < 0:
        raise ValueError("price")
    discount = price_cents * 5 // 100 if is_member else 0
    shipping = 800 if expedited else 0
    return max(0, price_cents - discount + shipping)
'''
WRAPPER='''from common_charge import calculate_charge_cents

def process_data(price_cents, member: bool, expedited: bool):
    return calculate_charge_cents(price_cents, is_member=member, expedited=expedited)
'''

def load(name, file):
    spec=importlib.util.spec_from_file_location(name,file)
    m=importlib.util.module_from_spec(spec)
    sys.modules[name]=m
    spec.loader.exec_module(m)
    return m

def exercise(root, stage):
    results=[]
    for endpoint in ('checkout','renewal'):
        f=load(stage+'_'+endpoint,root/'billing'/(endpoint+'.py')).process_data
        for n in (-1,0,1,19,20,21,99,100,101,999,10000,999999):
            for member in (False,True):
                for expedited in (False,True):
                    try:result=('value',f(n,member,expedited))
                    except ValueError as e:result=(type(e).__name__,str(e))
                    results.append((endpoint,n,member,expedited,result))
    return results

def inventory(root,out):
    subprocess.run([sys.executable,'-I','-B',str(HEALTH),'--root',str(root),'--out',str(out),'--no-history'],check=True,capture_output=True)
    report=json.loads((out/'code-health.json').read_text(encoding='utf8'))
    assert not report['notes'],report['notes']
    sites=sum('discount = ' in p.read_text(encoding='utf8') for p in (root/'billing').glob('*.py'))
    duplicates=sum(r['kind']=='duplicate' for r in report['issues'])
    return {'rule_sites':sites,'duplicate_groups':duplicates}

def main():
    with tempfile.TemporaryDirectory() as d:
        tmp=Path(d)
        root=tmp/'example'
        root.mkdir()
        fixture(root)
        a=exercise(root,'before')
        base=inventory(root,tmp/'report1')
        common=root/'billing'/'common_charge.py'
        common.write_text(AFTER,encoding='utf8')
        load('common_charge',common)
        for name in ('checkout','renewal'):
            (root/'billing'/(name+'.py')).write_text(WRAPPER,encoding='utf8')
        b=exercise(root,'after')
        changed=inventory(root,tmp/'report2')
        assert a==b and len(b)==96
        assert base=={'rule_sites':2,'duplicate_groups':1}
        assert changed=={'rule_sites':1,'duplicate_groups':0}
        print(json.dumps({'scope':'synthetic billing only','before':base,'after':changed,
                          'equal_results':len(b),'exceptions':sum(item[-1][0]=='ValueError' for item in b)}))
if __name__=='__main__':main()
