"""T10 and T12. Test independent delivery archives in new Chinese paths."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/'examples'))
import site_demo
ENTRIES={'code-insight-design':('code-insight','design','design-draft.md'),
         'code-health':('code-health','quality','code-health.md'),
         'hotspot-analysis':('hotspot-analysis','hotspots','hotspots.md'),
         'refactor-advisor':('refactor-advisor','advise','refactor-tasks.json'),
         'dfx-review':('dfx-review','dfx','dfx.json'),
         'log-retention':('log-retention','logs','log-retention.json')}

def verify(root):
    manifest=root/'SHA256SUMS.txt'
    paths={p.relative_to(root).as_posix() for p in root.rglob('*') if p.is_file() and p!=manifest}
    actual={}
    for line in manifest.read_text('utf8').splitlines():
        h,path=line.split('  ',1)
        assert path in paths and path not in actual,path
        actual[path]=h
        assert hashlib.sha256((root/path).read_bytes()).hexdigest()==h,path
    assert paths==set(actual),paths-set(actual)
    count=0
    for path in sorted(paths):
        p=root/path
        assert not p.is_symlink() and p.suffix!='.pyc' and not set(p.parts)&{'.git','__pycache__'}
        if p.suffix=='.py':ast.parse(p.read_text('utf8'),feature_version=(3,9))
        if p.suffix=='.json':json.loads(p.read_text('utf8'))
        if p.suffix=='.jsonl':
            for line in p.read_text('utf8').splitlines():json.loads(line)
        if p.suffix=='.md':
            text=p.read_text('utf8')
            assert len(re.findall(r'(?m)^\s*```',text))%2==0,p
            for url in re.findall(r'\[[^\]\n]*\]\(([^)\n]+)\)',text):
                if url.startswith(('https://','http://','#')):continue
                f=(p.parent/url.split('#')[0]).resolve()
                assert root in f.parents and f.exists(),(path,url)
                count+=1
    return count
def unpack(z,dest):
    with zipfile.ZipFile(z) as f:
        assert f.testzip() is None
        assert len(set(f.namelist()))==len(f.namelist())
        for n in f.namelist():
            assert '\\' not in n and not n.startswith('/') and '..' not in Path(n).parts and ':' not in n
        f.extractall(dest)
    roots=list(dest.iterdir())
    assert len(roots)==1 and roots[0].is_dir(),roots
    root=roots[0]
    return root,verify(root)
def run(*args):
    proc=subprocess.run([sys.executable,'-I','-B',*map(str,args)],timeout=150,capture_output=True)
    if proc.returncode:raise RuntimeError(proc.stderr.decode('utf8','replace'))
    return proc.stdout
def validate(root,project,work,item,skill,mode,file):
    code=root/'skills'
    n=6 if item=='code-insight' else 1
    assert len(list(code.rglob('SKILL.md')))==n
    installer=work/'客户端 空间'/item
    run(root/'install.py','--dest',installer)
    for i,script in enumerate([root/'run.py',installer/skill/'scripts'/'run.py']):
        if (root/'VERSION').exists():
            assert run(script,'--version').strip()==(root/'VERSION').read_bytes().strip(),script
        path=work/(item+' 报告 '+str(i))
        is_swarm=(code/'_reverse_core/swarm.py').is_file() or (code/skill/'scripts/_reverse_core/swarm.py').is_file()
        extra=['--host-slots','3','--explain'] if is_swarm else []
        run(script,*([mode] if i==0 else []),'--root',project,'--out',path,*extra)
        assert (path/file).is_file(),item
        run(script,'check',path)
        report=json.loads((path/'run.json').read_text('utf8'))
        assert report['mode']==mode,report['mode']
        if is_swarm:
            assert run(script,'swarm','guide') and run(script,'swarm','guide','--role','worker')
            batch=json.loads(run(script,'swarm','next',path,'--root',project))
            assert batch['tasks'],(item,mode)
            for t in batch['tasks']:
                if report["review"].get("schema") in ("1.1", "1.2", "1.3", "1.4"):
                    assert all(r["ref"] for r in t["evidence"])
                    assert t["reply_template"]["task_id"] == t["task_id"]
                for ref in t['read_once']:
                    assert Path(ref).is_file() and Path(ref).is_relative_to(installer if i else root),ref
    if item=='dfx-review':
        run(root/'run.py','hot-dfx','--root',project,'--out',work/'独立热点 DFx')
    print(f'{item} | {mode} | {file} | 解压调用及独立安装均通过',flush=True)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--archive',type=Path,help='完整 ZIP，源码仓库中默认验证 dist/code-insight.zip')
    a=p.parse_args()
    if not a.archive and not (BASE/'packages').is_dir():
        a.archive=BASE/'dist/code-insight.zip'
    if a.archive and not a.archive.is_file():
        p.error('请先运行 python -I -B tools/build.py，或用 --archive 指定完整 ZIP')
    with tempfile.TemporaryDirectory(prefix='Code Insight 独立验收 ') as t:
        work=Path(t).resolve()
        project=site_demo.build(work/'业务 样例')
        (project/'service/logback.xml').write_text('<configuration><appender name="A"><rollingPolicy class="TimeBasedRollingPolicy"><maxHistory>7</maxHistory></rollingPolicy></appender></configuration>',encoding='utf8')
        root=BASE
        if a.archive:
            root,links=unpack(a.archive,work/'总包 解压')
            print('完整包校验及本地链接通过',links,flush=True)
            validate(root,project,work,'code-insight','code-insight','full','dfx.md')
        # Original 2.0.0 archives predate the VERSION file.
        version=(root/'VERSION').read_text('ascii').strip() if (root/'VERSION').exists() else '2.0.0'
        assert re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+',version),version
        assert {f.name for f in (root/'packages').glob('*.zip')}=={f'{item}-{version}.zip' for item in ENTRIES}
        for item,(name,mode,file) in ENTRIES.items():
            single,links=unpack(root/'packages'/f'{item}-{version}.zip',work/('独立 解压 '+item))
            assert single.name==f'{item}-{version}'
            if (root/'VERSION').exists():
                assert (single/'VERSION').read_bytes()==(root/'VERSION').read_bytes()
            validate(single,project,work,item,name,mode,file)
if __name__=='__main__':main()
