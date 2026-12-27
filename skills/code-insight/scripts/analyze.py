#!/usr/bin/env python3
"""Offline source inventory for the code-to-design skill. No imports from the target."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
import argparse, collections, hashlib, json, os, re, subprocess
from datetime import datetime
sys.path.insert(0,str(Path(__file__).resolve().parent))
import java_scan, python_scan, storage, report

SKILL=Path(__file__).resolve().parents[1]
EXCLUDE=set('''.git .hg .svn .gradle .mypy_cache .tox .pytest_cache __pycache__ .venv venv env
build target dist site-packages vendor node_modules .idea .vscode .agents .claude .cline .codex
.opencode .cursor .cache .next .ruff_cache .skills .terraform'''.split())
EXT=set('.java .py .sql .xml .yaml .yml .properties .conf .toml .ini .gradle .kts .proto .cfg .sh .json .service'.split())
SENSITIVE=re.compile(r'(^\.env|^\.npmrc|\.pem$|\.key$|\.p12$|\.jks$|credential|secrets?([._-]|$)|id_rsa|password[s.]?)',re.I)
def git(root,*args):
    try:
        env={k:v for k,v in os.environ.items() if not k.upper().startswith('GIT_')}
        env.update(GIT_NO_LAZY_FETCH='1',GIT_TERMINAL_PROMPT='0',GIT_ALLOW_PROTOCOL='')
        return subprocess.run(['git','--no-optional-locks','-c','protocol.allow=never','-c','core.fsmonitor=false','-C',str(root),*args],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=25,env=env,check=True).stdout.decode('utf-8','replace')
    except (OSError,subprocess.SubprocessError):
        return None

def version(root,base,scope):
    head=(git(root,'rev-parse','--verify','HEAD') or '').strip()
    state=dict(head=head or None,base=None,merge_base=None,scope='all',changes={},notes=[])
    if not head:
        state['notes'].append('没有可用的本地提交历史，按目录快照分析。')
        return state
    if scope=='all': return state
    guesses=[base] if base else [x for x in [(git(root,'symbolic-ref','--short','refs/remotes/origin/HEAD') or '').strip(),'origin/main','origin/master','main','master'] if x]
    branch=(git(root,'branch','--show-current') or '').strip()
    for ref in guesses:
        if not re.fullmatch(r'[a-zA-Z0-9_][a-zA-Z0-9_./-]*',ref):
            continue
        if not base and ref==branch: continue
        ancestor=(git(root,'merge-base',ref,'HEAD') or '').strip()
        if not ancestor: continue
        if not base and ancestor==head: break
        state.update(base=ref,merge_base=ancestor)
        break
    if not state['base']:
        state['notes'].append('未确定分支基线，仅识别本地工作区变化。无可识别变化时回退到全量快照。')
        if base:
            state['notes'].append('用户指定的目标版本无法在本地解析，不能断言分支差异。')
    elif not base:
        state['notes'].append('比较基线为自动选取，请核对实际合入目标。')
    diff=git(root,'diff','--no-ext-diff','--no-textconv','--no-renames','--relative','--name-status','-z',state['merge_base'] or 'HEAD','--','.')
    new=git(root,'ls-files','--others','--exclude-standard','-z','--','.')
    if diff is None or new is None:
        state['notes'].append('本地差异读取不全，回退到全量快照。')
        return state
    d=diff.split('\0')
    changes={v:k for k,v in zip(d[::2],d[1::2]) if v}
    changes.update({k:'?' for k in new.split('\0') if k})
    state['changes']={k:v for k,v in sorted(changes.items()) if include(k)}
    if state['changes']: state['scope']='changes'
    else: state['notes'].append('扫描范围内无可识别变化，改用目录快照。')
    return state

def include(path):
    p=Path(path)
    return not (SENSITIVE.search(p.name) or set(p.parts[:-1])&EXCLUDE or
        'docs/reverse-design/' in p.as_posix() or p.name.endswith(('.min.js','.lock','.map')) or
        p.name in ('package-lock.json','composer.lock')) and (
        p.suffix.lower() in EXT or p.name.lower().startswith(('dockerfile','requirements','logrotate','containerfile')))

def walk(root,out,skipped):
    def err(e):
        skipped.append({'path':os.path.relpath(e.filename or root, root),'reason':'目录无法读取'})
    for folder,dirs,names in os.walk(root,onerror=err):
        path=Path(folder)
        dirs[:]=sorted(d for d in dirs if d not in EXCLUDE and not (path/d).is_symlink() and
                    path/d not in (out,root/'docs'/'reverse-design',SKILL,SKILL.parent/'log-retention',SKILL.parent/'code-health') and
                    not (path/d/'.code-to-design-output').is_file())
        for name in sorted(names):
            f=path/name
            rel=f.relative_to(root).as_posix()
            if include(rel) and not f.is_symlink() and f.is_file(): yield rel,f

def dump(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf8')

def logscan(root,out,option):
    if option=='off': return {'status':'按要求跳过'}
    # Resolve only a bundled sibling (or an explicitly supplied skill path).
    folder=SKILL.parent/'log-retention' if option=='auto' else Path(option).expanduser().resolve()
    script=folder/'scripts'/'scan_logs.py'
    if not script.is_file() or script.is_symlink() or folder.is_symlink():
        return {'status':'未找到同级 log-retention，使用子 Skill 独立运行后再合并。'}
    try:
        subprocess.run([sys.executable,'-I','-B',str(script),'--root',str(root),'--out',str(out)],
                       timeout=300,check=True,capture_output=True)
        data=json.loads((out/'log-retention.json').read_text('utf8'))
        return {'status':'已执行静态检查','summary':data['summary']}
    except (OSError,subprocess.SubprocessError,ValueError,KeyError) as e:
        return {'status':'子任务未完成，其他部分已保留。原因 '+type(e).__name__}

def healthscan(root,out,args):
    if args.health=='off':return {'status':'按要求跳过'}
    folder=SKILL.parent/'code-health' if args.health=='auto' else Path(args.health).expanduser().resolve()
    script=folder/'scripts'/'health.py'
    if not script.is_file() or script.is_symlink() or folder.is_symlink():
        return {'status':'未找到同级 code-health，需单独补充体检。'}
    cmd=[sys.executable,'-I','-B',str(script),'--root',str(root),'--out',str(out),'--days',str(args.days),
         '--limit',str(args.limit),'--top',str(args.top)]
    if args.no_history:cmd.append('--no-history')
    try:
        result=subprocess.run(cmd,timeout=600,check=True,capture_output=True)
        return {'status':'已采集','summary':json.loads(result.stdout)}
    except (ValueError,subprocess.SubprocessError,OSError) as e:
        return {'status':'体检子任务未完成，其他部分已保留。原因 '+type(e).__name__}

def main():
    parser=argparse.ArgumentParser(description='Java / Python 逆向设计 · 离线证据采集和初稿')
    parser.add_argument('--root',type=Path,default=Path.cwd(),help='目标工程或模块根目录')
    parser.add_argument('--out',type=Path,help='新目录，默认 docs/reverse-design/时间戳')
    parser.add_argument('--scope',choices=['all','auto','changes'],default='auto',help='优先分析变更或全量')
    parser.add_argument('--base',help='目标分支、标签或提交，本地读取')
    parser.add_argument('--logs',default='auto',help='auto、off 或日志 Skill 的绝对路径')
    parser.add_argument('--max-mib',type=int,default=2,help='单个源码文件大小限制')
    parser.add_argument('--health',default='auto',help='auto、off 或体检 Skill 的绝对路径')
    parser.add_argument('--days',type=int,default=180,help='热点回溯天数')
    parser.add_argument('--limit',type=int,default=1500,help='历史提交上限')
    parser.add_argument('--top',type=int,default=15,help='体检摘要显示上限')
    parser.add_argument('--no-history',action='store_true',help='关闭热点历史统计，保留静态体检')
    args=parser.parse_args()
    if min(args.days,args.limit,args.top)<1:parser.error('历史窗口、条数和摘要上限需为正整数。')
    root=args.root.resolve()
    raw=args.out or root/'docs'/'reverse-design'/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    out=raw.resolve()
    if not root.is_dir() or root==out or out in root.parents or args.max_mib<1:
        parser.error('请提供有效的源码目录与独立输出目录，大小限制需为正整数。')
    if raw.is_symlink() or (out.exists() and (not out.is_dir() or any(out.iterdir()))):
        parser.error('输出路径已有内容或是符号链接，请使用新目录或省略 --out。')
    if args.scope=='all' and args.base: parser.error('--scope all 不使用 --base。')
    context=version(root,args.base,args.scope)
    out.mkdir(parents=True,exist_ok=True)
    (out/'.code-to-design-output').touch(exist_ok=False)
    changes=context['changes']
    files=[]; skipped=[]; counts=collections.Counter(); focus=collections.Counter()
    refs=collections.defaultdict(list)
    paths=sorted(walk(root,out,skipped),key=lambda item:(item[0] not in changes,item[0]))
    qid=0
    with (out/'evidence.jsonl').open('w',encoding='utf8') as stream:
        for rel,f in paths:
            try:
                if f.stat().st_size>args.max_mib*1024*1024: raise OverflowError()
                raw=f.read_bytes()
                text=raw.decode('utf-8-sig')
                if '\x00' in text: raise ValueError()
            except (OSError,UnicodeError,ValueError,OverflowError) as ex:
                skipped.append({'path':rel,'reason':type(ex).__name__});continue
            lang=f.suffix.lower()
            info=dict(path=rel,sha256=hashlib.sha256(raw).hexdigest(),change=changes.get(rel,'-'),size=len(raw),type=lang)
            files.append(info)
            try:
                fn={'.py':python_scan.scan,'.java':java_scan.scan}.get(lang,storage.other)
                records=fn(rel,text)
            except Exception as e:
                skipped.append({'path':rel,'reason':type(e).__name__,'line':getattr(e,'lineno',None)})
                records=[]
            if not records:
                records=[dict(kind='file',owner='',name=f.name,detail='文件存在，内容需复核',line=1)]
            info['first']=qid+1
            for rec in sorted(records,key=lambda c:c['line']):
                kind=rec['kind']
                qid+=1
                rec.update(id='E%06d'%qid,path=rel,change=info['change'])
                counts[kind]+=1
                if rel in changes: focus[kind]+=1
                stream.write(json.dumps(rec,ensure_ascii=False)+'\n')
                if len(refs[kind])<500 and kind not in {'file','method','test'}: refs[kind].append(rec)
            info['last']=qid
    log=logscan(root,out,args.logs)
    health=healthscan(root,out,args)
    manifest=dict(version='1.0',project=root.name,context=context,counts=dict(counts),focus_counts=dict(focus),
                  total=qid,files=files,skipped=skipped,logs=log,health=health,max_mib=args.max_mib)
    dump(out/'inventory.json',manifest)
    (out/'design-draft.md').write_text(report.draft(manifest,refs),encoding='utf8')
    print(json.dumps(dict(out=str(out),scope=context['scope'],files=len(files),skipped=len(skipped),counts=dict(counts),logs=log,health=health),ensure_ascii=True))
if __name__=='__main__': main()
