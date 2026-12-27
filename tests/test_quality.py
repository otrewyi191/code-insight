"""T02–T04. Only disposable projects are versioned. Never execute their sources."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

BASE = Path(__file__).resolve().parents[1]
SCRIPTS = BASE / 'skills/code-health/scripts'
sys.path.insert(0,str(SCRIPTS))
import quality

CANARY='PRIVATE_DUMMY_VALUE_777'


class StaticChecks(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory(prefix='质量 专项')
        self.addCleanup(d.cleanup)
        self.tmp=Path(d.name)
        self.root=self.tmp/'业务 样例'
        self.root.mkdir()
        self.ctx=dict(root=self.root,run_id='test',repo='R-qa',selected=None,paths=[],top=15)

    def test_T02_mixed_change_uses_distinct_positions(self):
        for path,old,new,owner in [
            ('api.py','def retail(x):\n    return x * 4\n',
             'def retail(x):\n    return x * 5\n\ndef tier4(x):\n    return x > 40\n',''),
            ('Api.java','class Api {\n    int retail(int x) { return x * 4; }\n}\n',
             'class Api {\n    int retail(int x) { return x * 5; }\n    boolean tier4(int x) { return x > 40; }\n}\n','Api.')]:
            reason,event=quality.evolution._delta(path,old,new,None,False,False)
            self.assertEqual(reason,'')
            self.assertEqual(event['growth_locations'][0]['symbol'],owner+'tier4')
            self.assertEqual(event['old_locations'][0]['symbol'],owner+'retail')
            self.assertEqual(event['new_methods'],[owner+'tier4'])

    def test_T04_static_no_history_and_no_external_calls(self):
        source='''def process_data(value, ready: bool, expedited: bool):
    result = value * 5
    if result < 2:
        raise ValueError("PRIVATE_DUMMY_VALUE_777")
    return result + 20 if ready else value
'''
        self.ctx['after']={'a.py':'import b\n'+source,'b.py':'import a\n'+source,
                           'tests/test_foo.py':source,'Config.java':'class Config { static int mode = 1; }\n'}
        out=self.tmp/'体检'
        with patch.object(subprocess,'run',side_effect=AssertionError('静态模式不应读 Git')):
            d=quality.static(self.ctx,out)
        self.assertEqual(d['source_files'],3)
        self.assertTrue({'duplicate','cycle','semantics','naming','state'}<={x['kind'] for x in d['issues']})
        self.assertNotIn(CANARY,str(d))
        self.assertEqual(set(p.name for p in out.iterdir()),{'code-health.md','code-health.json'})
        with self.assertRaises(FileExistsError):
            quality.static(self.ctx,out)
        self.ctx['selected']=[]
        self.assertEqual(quality.static(self.ctx,self.tmp/'no-eligible')['issues'],[])
        saved=json.loads((out/'code-health.json').read_text(encoding='utf8'))
        with patch.object(quality,'static',side_effect=AssertionError('不得重新扫描已校验的质量报告')):
            tasks=quality.advise(self.ctx,self.tmp/'任务',quality=saved)
        self.assertTrue(all(not item['execution_allowed'] for item in tasks['tasks']))
        self.assertTrue(all(item['metric']['baseline']>item['metric']['target'] for item in tasks['tasks']))
        self.assertTrue(all(item['severity']=='待确认' for item in tasks['tasks']))
        duplicate=next(x for x in tasks['tasks'] if x['kind']=='duplicate')
        self.assertEqual((duplicate['metric']['baseline'],duplicate['metric']['target']),(2,1))
        policy=self.tmp/'priority.json'
        rule=dict(version='company-1',thresholds={'P0':40,'P1':30,'P2':20},
                  items={duplicate['issue_id']:dict(impact=3,defects=3,confidence=3)})
        policy.write_text(json.dumps(rule),encoding='utf8')
        second=quality.advise(self.ctx,self.tmp/'重排',quality=saved,policy=policy)
        top=second['tasks'][0]
        self.assertEqual(top['priority'],'P0')
        self.assertEqual(top['task_id'],duplicate['task_id'])
        self.assertEqual(top['score'],sum(top['contributions'].values()))
        for invalid in ('{"version":"1","version":"2"}','{"version":"1","weights":{"unknown":4}}',
                        '{"version":"1","thresholds":{"P0":10}}'):
            policy.write_text(invalid,encoding='utf8')
            with self.assertRaises(ValueError):
                quality.advise(self.ctx,self.tmp/'invalid',quality=saved,policy=policy)


@unittest.skipUnless(shutil.which('git'),'requires local Git')
class HistoryChecks(unittest.TestCase):
    setUp=StaticChecks.setUp

    def git(self,*args):
        return subprocess.run(['git','-c','core.hooksPath='+os.devnull,'-c','core.autocrlf=false','-C',str(self.root),*args],
                              check=True,env=self.env,capture_output=True).stdout.decode('utf8').strip()

    def put(self,path,text):
        file=self.root/path
        file.parent.mkdir(exist_ok=True,parents=True)
        file.write_text(text,encoding='utf8')

    def commit(self,title):
        self.day+=1
        stamp=(datetime.now(timezone.utc)-timedelta(days=40-self.day)).isoformat()
        self.env.update(GIT_AUTHOR_DATE=stamp,GIT_COMMITTER_DATE=stamp)
        self.git('add','--all')
        self.git('commit','-q','-m',title)
        return self.git('rev-parse','HEAD')

    def history(self):
        self.env={k:v for k,v in os.environ.items() if not k.upper().startswith('GIT_')}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull,GIT_CONFIG_NOSYSTEM='1',GIT_AUTHOR_NAME=CANARY,
                        GIT_COMMITTER_NAME=CANARY,GIT_AUTHOR_EMAIL='demo@example.invalid',GIT_COMMITTER_EMAIL='demo@example.invalid')
        self.day=0
        self.git('init','-q')
        self.git('symbolic-ref','HEAD','refs/heads/main')
        self.put('bill.py','class Bill:\n    def rate(self, x):\n        return x * 2\n    def stable(self):\n        return 44\n')
        self.put('Counters.java','class Counters {\n    int count(int n) { return n + 1; }\n}\n')
        self.put('deprecated.py','def obsolete():\n    return 1\n')
        self.commit('bootstrap')
        self.git('tag','baseline')
        self.put('bill.py','# format-only\nclass Bill:\n    def rate(self,x):\n        return x*2\n    def stable(self):\n        return 44\n')
        self.commit('feat: '+CANARY)
        for i in range(1,5):
            name='bill.py' if i<3 else 'ledger.py'
            lines=''.join(f'        if x == {n}:\n            return {n+10}\n' for n in range(i))
            self.put(name,'class Bill:\n    def rate(self, x):\n'+lines+f'        return x * {i+2}\n    def stable(self):\n        return 44\n')
            self.put('Counters.java',f'class Counters {{\n    int count(int n) {{ return n + {i+1}; }}\n}}\n')
            self.put(f'conf/option{i}.properties','enabled=true\npassword='+CANARY+'\n')
            self.commit('feat: REQ-7 '+CANARY)
            if i==2:
                self.git('mv','bill.py','ledger.py')
                self.commit('rename')
        self.git('tag','extended')
        self.put('generated/Adapter.java','class Adapter {}')
        self.put('tests/test_feature.py','def test_x(): pass\n')
        self.put('third_party/bar.py','class Bar: pass\n')
        self.commit('noisy')
        for n in range(12):
            self.put('new/f'+str(n)+'.py','A = 1\n')
        self.commit('bulk import')
        for n in range(6):
            self.put('new/f'+str(n)+'.py','A = 2\n')
        self.commit('mechanical replacement')
        self.git('checkout','-qb','side')
        self.put('other.py','def task():\n    return 2\n')
        self.commit('feat: unrelated')
        self.git('checkout','-q','main')
        self.git('rm','-q','deprecated.py')
        self.commit('fix: remove unused feature')
        self.git('merge','-q','--no-ff','side','-m','merge')
        self.ctx['target']=self.git('rev-parse','HEAD')

    def test_T02_T03_isolated_history_rename_noise_and_exact_symbols(self):
        self.history()
        out=self.tmp/'hot'
        with patch.object(quality,'static',side_effect=AssertionError('不应调用静态检查')), \
             patch.object(quality,'advise',side_effect=AssertionError('不应生成重构建议')):
            d=quality.hotspots(self.ctx,out)
        self.assertEqual(set(p.name for p in out.iterdir()),{'hotspots.json','hotspots.md'})
        self.assertEqual(d['status'],'ok',d['notes'])
        self.assertNotIn(CANARY,str(d))
        self.assertNotIn('example.invalid',str(d))
        for k in ('roots','merges','pure_move','format','bulk','mechanical','generated','vendor','test'):
            self.assertEqual(d['excluded'].get(k),1,k)
        self.assertEqual(d['ticket_signals'],1)
        self.assertEqual(d['mean_files_per_ticket_signal'],6.0)
        first=d['growth'][0]
        self.assertEqual((first['path'],first['added_branches'],first['overlap']),('ledger.py',4,4))
        self.assertTrue(first['growth']['frequent'])
        self.assertEqual(first['trend']['before']['branches'],0)
        self.assertEqual(first['trend']['after']['branches'],4)
        self.assertNotIn('deprecated.py',d['paths'])
        self.assertEqual([x['key'] for x in d['methods'] if 'stable' in x['key']],[])
        counts={x['key']:x['hits'] for x in d['methods']}
        self.assertEqual(counts['ledger.py::Bill.rate'],4)
        self.assertEqual(counts['Counters.java::Counters.count'],4)
        self.assertEqual(counts['deprecated.py::obsolete'],1)
        self.assertTrue(all(x['together']==4 and x['b_given_a']==1.0 for x in d['pairs']))
        self.assertEqual({x['kind'] for x in d['pairs']},{'file','class','method'})
        filtered=quality.hotspots(dict(self.ctx,history_range='baseline..extended',symbol='Bill.rate'),self.tmp/'scope')
        self.assertEqual(filtered['paths'],['ledger.py'])
        self.assertEqual(filtered['commits'],4)
        scoped=quality.hotspots(dict(self.ctx,paths=['ledger.py']),self.tmp/'renamed')
        self.assertEqual(scoped['commits'],4)
        self.assertEqual(scoped['paths'],['ledger.py'])
        shortened=quality.hotspots(dict(self.ctx,limit=1),self.tmp/'one')
        self.assertTrue(shortened['truncated'])
        self.assertEqual(shortened['status'],'partial')
        self.assertEqual(shortened['commits'],0)

    def test_T04_reasonable_growth_and_reuse(self):
        self.history()
        hot=quality.hotspots(self.ctx,self.tmp/'hot')
        self.ctx['after']={p.relative_to(self.root).as_posix():p.read_text(encoding='utf8') for p in self.root.rglob('*')
                           if p.suffix in ('.java','.py')}
        self.ctx['selected']=hot['paths']
        q=quality.static(self.ctx,self.tmp/'static')
        suggestions=quality.advise(self.ctx,self.tmp/'advice',hot,q)
        focused=[x for x in suggestions['focus'] if x['rank']==1]
        self.assertEqual({x['kind'] for x in focused},{'growth','edits'})
        self.assertTrue(all(x['focus'] and len(x['samples'])==4 for x in focused))
        self.assertTrue(any(x['decision'].startswith('暂不重构') for x in suggestions['observe'] if x['path']=='ledger.py'))
        hot2=json.loads((self.tmp/'hot/hotspots.json').read_text(encoding='utf8'))
        q2=json.loads((self.tmp/'static/code-health.json').read_text(encoding='utf8'))
        with patch.object(subprocess,'run',side_effect=AssertionError('应复用已校验证据')):
            reused=quality.advise(self.ctx,self.tmp/'reuse',hot2,q2)
        self.assertEqual(suggestions,reused)


if __name__=='__main__':
    unittest.main()
