"""Smoke tests for the complete portable bundle on a disposable local project."""
import os
import sys
from pathlib import Path
import json
import tempfile
import subprocess
import shutil
import unittest

BASE=Path(__file__).resolve().parents[1]
SKILLS=Path(os.environ.get('SKILLS_DIR') or BASE/'skills')
SCAN=SKILLS/'code-to-design/scripts/analyze.py'
CHECK=SCAN.with_name('evidence.py')
HEALTH=SKILLS/'code-health/scripts/health.py'

def cli(script,*args,ok=True):
    run=subprocess.run([sys.executable,'-I','-B',str(script),*map(str,args)],capture_output=True)
    if bool(run.returncode)==ok: raise AssertionError((run.returncode,run.stdout[-500:],run.stderr[-500:]))
    return run.stdout

def read(p):
    return json.loads(p.read_text(encoding='utf8'))

class HealthTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/'代码 样本'
        self.root.mkdir()
        self.out=Path(self.tmp.name)/'out'

    def test_agent_dispatch_and_snapshot(self):
        (self.root/'left.py').write_text('import right\n',encoding='utf8')
        (self.root/'right.py').write_text('import left\n',encoding='utf8')
        cli(SCAN,'--root',self.root,'--out',self.out,'--no-history')
        report=read(self.out/'code-health.json')
        self.assertFalse(report['notes'])
        self.assertTrue(any(i['kind']=='cycle' for i in report['issues']))
        self.assertFalse(report['methods'])
        cli(CHECK,'check',self.out,'--root',self.root,'--draft')
        (self.root/'right.py').write_text('x=3\n',encoding='utf8')
        cli(CHECK,'check',self.out,'--root',self.root,'--draft',ok=False)
        cli(CHECK,'check',self.out,ok=False)
        cli(HEALTH,'--root',self.root,'--out',self.out,ok=False)

    def test_skip_both(self):
        cli(SCAN,'--root',self.root,'--out',self.out,'--logs','off','--health','off')
        self.assertFalse((self.out/'code-health.json').exists())
        self.assertFalse((self.out/'log-retention.json').exists())
        cli(CHECK,'check',self.out,'--draft')

    @unittest.skipUnless(shutil.which('git'),'Git needed for hotspot demo')
    def test_git_signals_duplicates_and_coupling(self):
        cli(BASE/'examples/hotspot_demo.py','--out',self.out)
        data=read(self.out/'code-health.json')
        h=data['history']
        self.assertEqual(h['status'],'ok')
        self.assertEqual(h['commits'],6)
        self.assertEqual(h['excluded']['roots'],1)
        self.assertEqual(h['pairs'][0]['together'],4)
        self.assertEqual(h['pairs'][0]['confidence'],1.0)
        self.assertTrue(any(r['path']=='offers' and r['new_files']==4 and r['edit_commits']==0 for r in h['directories']))
        self.assertEqual(len([m for m in data['methods'] if m['hits']==4]),2)
        self.assertTrue({'duplicate','cycle','naming','semantics'}<={r['kind'] for r in data['issues']})
        self.assertEqual(data['issues'][0]['priority'],'A')
        self.assertNotIn('demo@example.invalid',str(data))
        self.assertNotIn('promotion 1',str(data))

    @unittest.skipUnless(shutil.which('git'),'Git needed for hotspot demo')
    def test_measured_change(self):
        result=json.loads(cli(BASE/'examples/measure_refactor.py'))
        self.assertEqual(result['equal_results'],96)
        self.assertEqual(result['before']['rule_sites'],2)
        self.assertEqual(result['after']['rule_sites'],1)

    def test_installer_does_not_overwrite(self):
        install=BASE/'install.py'
        cli(install,'--project',self.root,'--scan')
        for name in ('code-insight','code-health','log-retention','hotspot-analysis','refactor-advisor','dfx-review'):
            self.assertTrue((self.root/'.cline/skills'/name/'SKILL.md').is_file())
        cli(install,'--project',self.root)
        inv=next((self.root/'docs/reverse-design').glob('*/inventory.json'))
        self.assertEqual(read(inv)['files'],[])
        f=self.root/'.cline/skills/code-health/SKILL.md'
        f.write_text('local',encoding='utf8')
        cli(install,'--project',self.root,ok=False)
        self.assertEqual(f.read_text(encoding='utf8'),'local')

if __name__=='__main__':unittest.main()
