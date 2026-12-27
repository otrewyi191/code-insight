"""Black-box acceptance tests using disposable repositories and the shipped CLI."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

KIT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(KIT/'examples'))
import site_demo
EXPECTED=json.loads((KIT/'tests/expect-site.json').read_text('utf8'))
def read(d,f):return json.loads((d/f).read_text('utf8'))
def load(d):return read(d,'run.json')
def executed(d):return {m for m,s in load(d)['modules'].items() if s['status']!='skipped'}
def scan_files(d):
    return {p.relative_to(d):hashlib.sha256(p.read_bytes()).hexdigest() for p in d.rglob('*') if p.is_file() and '.git' not in p.parts}

@unittest.skipUnless(shutil.which('git'),'本地 Git 不可用')
class Integration(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(prefix='Code Insight 中文 ')
        self.addCleanup(temp.cleanup)
        self.work=Path(temp.name)
        self.project=site_demo.build(self.work/'示例 工程')
        self.env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull,GIT_CONFIG_NOSYSTEM='1',GIT_CEILING_DIRECTORIES=str(self.work))
        self.n=0

    def cli(self,*args,fail=False):
        result=subprocess.run([sys.executable,'-I','-B',str(KIT/'run.py'),*map(str,args)],
                              cwd=self.work,env=self.env,timeout=90,capture_output=True)
        self.assertEqual(result.returncode!=0,fail,result.stderr.decode('utf8','replace'))
        return result.stdout+result.stderr
    def run_case(self,*args,project=None):
        self.n+=1
        out=self.work/('运行 '+str(self.n))
        self.last=self.cli(*args,'--root',project or self.project,'--out',out)
        self.cli('check',out)
        return out
    def git(self,*args):
        return subprocess.run(['git','-C',str(self.project),*map(str,args)],env=self.env,capture_output=True,
                              timeout=15,check=True).stdout

    def test_T01_design_views_scope_and_git_images(self):
        allrepo=self.run_case('design','--scope','all')
        inv=read(allrepo,'inventory.json')
        self.assertTrue({'endpoint','exception','table','job','migration'}<=set(inv['counts']))
        doc=(allrepo/'design-draft.md').read_text('utf8')
        self.assertTrue(all(x in doc for x in ('逻辑视图','开发视图','过程视图','物理视图','场景视图','classDiagram','sequenceDiagram','erDiagram','/imports','HTTPException','history')))
        part=self.run_case('design','--base','main','--rev','site-sync')
        scope={x['path'] for x in read(part,'inventory.json')['files']}
        self.assertIn('db/V1__history.sql',scope)
        self.assertNotIn('api/receipt.py',scope)
        self.assertEqual(load(part)['base'],self.git('rev-parse','main').decode().strip())
        self.assertEqual(executed(part),{'design'})
        views=self.run_case('--ask','只画 4+1','--symbol','SiteJob.syncDaily')
        self.assertTrue((views/'views.md').exists())
        self.assertFalse((views/'design-draft.md').exists())
        self.assertNotIn('SiteJob.background',(views/'evidence.jsonl').read_text('utf8'))
        (self.project/'staged.py').write_text('def x(): return 1\n',encoding='utf8')
        self.git('add','staged.py')
        (self.project/'loose.py').write_text('x = 43\n',encoding='utf8')
        (self.project/'api/receipt.py').write_text('x = 1\n',encoding='utf8')
        for arg,paths in (('--staged',{'staged.py'}),('--unstaged',{'loose.py','api/receipt.py'}),('--worktree',{'staged.py','loose.py','api/receipt.py'})):
            got=self.run_case('design',arg)
            self.assertEqual({x['path'] for x in read(got,'changes.json')['changes']},paths)

    def test_T02_only_history(self):
        d=self.run_case('--ask','只统计最近 180 天的新增需求和存量修改热点，各取前 15 项。')
        self.assertEqual(executed(d),{'hotspots'})
        self.assertEqual(load(d)['source_count'],0)
        self.assertEqual({p.name for p in d.iterdir()},{'hotspots.json','hotspots.md','run.json','index.md','.code-to-design-output'})
        h=read(d,'hotspots.json')
        self.assertEqual(h['growth'][0]['growth']['count'],4)
        self.assertEqual(h['edits'][0]['edits']['count'],4)
        self.assertTrue(h['pairs'])
        self.assertTrue(any(x['key'].endswith('::retail') and x['hits']==4 for x in h['methods']))
        # Prove isolation using a separate runner with all design, logs, DFx and scoring sources absent.
        tmp=self.work/'isolated'
        shutil.copytree(KIT/'skills'/'_reverse_core',tmp/'skills'/'_reverse_core')
        shutil.copy2(KIT/'run.py',tmp/'run.py')
        src=tmp/'skills'/'code-health'/'scripts'
        src.mkdir(parents=True)
        for file in ('quality.py','history.py','methods.py','clones.py','evolution.py'):
            shutil.copy2(KIT/'skills'/'code-health'/'scripts'/file,src/file)
        out=self.work/'isolated-output'
        subprocess.run([sys.executable,'-I','-B',str(tmp/'run.py'),'hotspots','--root',str(self.project),'--out',str(out)],check=True,capture_output=True)
        self.assertEqual(h['growth'],read(out,'hotspots.json')['growth'])

    def test_T04_quality_and_reuse(self):
        d=self.run_case('--ask','只查耦合、冗余和业务语义')
        self.assertEqual(executed(d),{'quality'})
        self.assertIsNone(load(d)['head'])
        first=self.run_case('advise')
        task=read(first,'refactor-tasks.json')['tasks'][0]
        self.assertEqual([task['metric'][k] for k in ('baseline','target')],[2,1])
        self.assertFalse(task['execution_allowed'])
        policy=self.work/'priority.json'
        policy.write_text('{"version":"local-1","weights":{"duplication":2}}',encoding='utf8')
        other=self.run_case('--ask','复用上次报告重新给出重构建议','--reuse',first,'--policy',policy)
        m=load(other)['modules']
        self.assertEqual([m[k]['status'] for k in ('hotspots','quality','advise')],['reused','reused','ran'])
        new=read(other,'refactor-tasks.json')['tasks'][0]
        self.assertEqual(task['id'],new['id'])
        self.assertGreater(task['score'],new['score'])
        hotdfx=self.run_case('--ask','看最近半年热点中的 DFx 问题','--top','1')
        self.assertEqual(executed(hotdfx),{'hotspots','dfx'})
        self.assertLessEqual(load(hotdfx)['selected_count'],2)

    def test_T05_site_sync_and_regression(self):
        d=self.run_case('--ask','评审本次提交的 DFx')
        self.assertEqual(executed(d),{'dfx'})
        x=read(d,'dfx.json')
        self.assertEqual(set(EXPECTED['required'])-{r['rule_id'] for r in x['checks']},set())
        self.assertEqual(len(x['checks']),len({(r['scenario_id'],r['rule_id']) for r in x['checks']}))
        for path,methods in EXPECTED['paths'].items():
            for symbol,rules in methods.items():
                for rid,status in rules.items():
                    row=next(r for r in x['checks'] if (r['path'],r['symbol'],r['rule_id'])==(path,symbol,rid))
                    self.assertEqual(row['status'],status)
                    if status=='未满足':self.assertTrue(row['counter_ids'])
                    if status=='已满足':
                        self.assertTrue({path,'service/AuditAspect.java','service/App.java'}<={x['evidence'][k]['path'] for k in row['support_ids']})
        for tag,expected in EXPECTED['against'].items():
            item=self.run_case('dfx','--commit',tag)
            obj=read(item,'dfx.json')
            if tag=='format-only':
                self.assertEqual(obj['summary']['total'],expected)
                self.assertTrue(obj['exclusions'])
            else:
                row=next(c for c in obj['checks'] if c['symbol']=='SiteJob.syncDaily' and c['rule_id']=='DFX-AUD-001')
                self.assertEqual(row['attribution'],expected)
                self.assertTrue(row['baseline_evidence_ids'])
                self.assertTrue(any(obj['evidence'][e]['version']==obj['base'] for e in row['baseline_evidence_ids']))
        for ask,dim in [('只查操作审计','audit'),('只查 IPv6','ipv6'),('只检查中英文资源、站点时区、定时任务及夏令时。','globalization')]:
            x=read(self.run_case('--ask',ask,'--commit','site-sync'),'dfx.json')
            self.assertEqual(set(r['dimension'] for r in x['checks']),{dim})

    def test_T06_diagnosis_logs_and_public(self):
        x=read(self.run_case('--ask','只检查本次新增业务能否依靠生产默认日志定位问题。','--commit','site-sync'),'dfx.json')
        self.assertEqual(x['dimensions'],['diagnosis'])
        item=next(r for r in x['checks'] if r['rule_id']=='DFX-LOG-002' and r['symbol']=='SiteJob.syncDaily')
        self.assertIn('提前返回',str(item['diagnostic']))
        self.assertIn('口令',item['diagnostic']['forbidden'])
        log=self.run_case('--ask','只分析日志老化')
        self.assertEqual(executed(log),{'logs'})
        self.assertIn('待确认',str(read(log,'log-retention.json')['summary']['remote_retention']))
        (self.project/'service/AuditAspect.java').unlink()
        x=read(self.run_case('dfx','--worktree','--dimension','audit'),'dfx.json')
        self.assertFalse(any(c['status']=='已满足' and c['symbol']=='SiteJob.syncDaily' for c in x['checks']))

    def test_T07_release_different_from_dev(self):
        out=self.run_case('dfx','--base','main','--release','v1.0','--dimension','upgrade')
        x=read(out,'dfx.json')
        self.assertNotEqual(x['base'],x['release'])
        self.assertGreaterEqual(len(x['special']['upgrade_matrix']),9)
        only=self.run_case('dfx','--release','v1.0','--dimension','upgrade')
        self.assertEqual(load(only)['base'],load(only)['release'])

    def test_T09_cache_unknown_and_invalidation(self):
        cache=self.work/'缓存'
        def scan(*args):return self.run_case('dfx','--cache',cache,*args)
        x=scan('--base','main')
        y=scan('--base','main')
        self.assertEqual(load(y)['modules']['dfx']['status'],'reused')
        (self.project/'service/App.java').write_text('package demo; public class App {}',encoding='utf8')
        a=scan('--base','main')
        self.assertEqual(load(a)['modules']['dfx']['status'],'ran')
        (self.project/'service/application.properties').write_text('logging.level.root=WARN\n',encoding='utf8')
        b=scan('--base','main')
        self.assertIn('snapshot',load(b)['modules']['dfx']['reason'])
        rules=self.work/'rules';rules.mkdir()
        (rules/'custom.json').write_text('[{"action":"disable","id":"DFX-AUD-002"}]',encoding='utf8')
        c=scan('--base','main','--rules',rules)
        self.assertEqual(load(c)['modules']['dfx']['status'],'ran')
        self.assertIn('DFX-AUD-002',read(c,'dfx.json')['disabled_rules'])
        e=scan('--base','v1.0','--rules',rules)
        self.assertIn('base',load(e)['modules']['dfx']['reason'])
        plain=self.work/'no-git';plain.mkdir()
        (plain/'app.py').write_text('def f(): return 3\n',encoding='utf8')
        d=self.run_case('full','--scope','changes',project=plain)
        self.assertFalse(read(d,'hotspots.json')['growth'])
        self.assertTrue(all(c['kind']=='snapshot' for c in read(d,'changes.json')['changes']))
        self.assertTrue(any('基线' in s for s in load(d)['notes']))

    def test_T09_invalid_commit_and_shallow(self):
        invalid=self.run_case('hotspots','--commit','missing-tag')
        self.assertEqual(read(invalid,'hotspots.json')['commits'],0)
        shallow=self.work/'small'
        subprocess.run(['git','-c','protocol.file.allow=always','clone','--depth=1','--no-tags',self.project.as_uri(),str(shallow)],check=True,capture_output=True,env=self.env)
        out=self.run_case('hotspots',project=shallow)
        self.assertTrue(read(out,'hotspots.json')['shallow'])
        self.assertEqual(read(out,'hotspots.json')['commits'],0)
        self.assertEqual(load(out)['modules']['hotspots']['status'],'degraded')

    def test_T11_readonly_redacted(self):
        canary='NO_EXPORT_78e61a75af'
        p=self.project/'service/application.properties'
        p.write_text(p.read_text('utf8')+'db.password='+canary+'\n',encoding='utf8')
        self.git('add','service/application.properties')
        (self.project/'api/test_patch.py').write_text('open("EXECUTED","w")\n',encoding='utf8')
        (self.project/'api/other.py').write_text("import requests\nrequests.get('https://user:"+canary+"@service.invalid/path?token="+canary+"')\n",encoding='utf8')
        def snapshot():
            return (scan_files(self.project),self.git('show-ref'),self.git('ls-files','--stage'),(self.project/'.git/index').read_bytes())
        old=snapshot()
        cache=self.work/'cache'
        result=self.run_case('full','--cache',cache)
        self.assertEqual(old,snapshot())
        self.assertNotIn(canary.encode(),self.last)
        for where in (cache,result):
            for p in where.rglob('*'):
                if p.is_file():
                    raw=p.read_bytes()
                    self.assertNotIn(canary.encode(),raw,p.name)
                    self.assertNotIn(b'fixture@example.invalid',raw,p.name)
        self.cli('full','--root',self.project,'--out',result,fail=True)

    def test_T12_collate_and_integrity(self):
        demo=KIT/'examples/order-demo'
        d=self.run_case('design','--root',demo)
        self.assertEqual(len(read(d,'collection.json')['reports']),2)
        simple=self.run_case('design','--path','api')
        good=self.run_case('design','--path','service')
        self.cli('merge',simple,good,'--out',self.work/'merged')
        self.cli('check',self.work/'merged')
        (simple/'inventory.json').write_text('{}',encoding='utf8')
        self.cli('check',simple,fail=True)
if __name__=='__main__':unittest.main(verbosity=2)
