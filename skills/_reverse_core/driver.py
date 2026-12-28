"""Orchestrate explicit tasks. Route before touching the repository or importing analyzers."""
import collections
from datetime import datetime,timezone
import json
import os
from pathlib import Path
import re
import shutil
import sys
import time
import uuid
from route import VERSION,PLANS,TITLES,parse
from snapshot import collect,sha,digest,match

HERE=Path(__file__).resolve().parent
BUNDLED=HERE.parent.name!='scripts'
PARENT=HERE.parent if BUNDLED else HERE.parents[1]
NAMES={'code-insight':'design','dfx-review':'dfx','hotspot-analysis':'hotspots',
       'refactor-advisor':'advise','code-health':'quality','log-retention':'logs'}
def skill(name):
    if BUNDLED:return PARENT/name
    return PARENT if PARENT.name==name else HERE/'deps'/name

def dump(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
def read(path):return json.loads(path.read_text('utf8'))
def sha_file(path):
    import hashlib
    h=hashlib.sha256()
    with path.open('rb') as f:
        for buf in iter(lambda:f.read(1024*1024),b''):h.update(buf)
    return h.hexdigest()
def signature(folder):
    if not folder:return None
    if folder.is_file():return sha_file(folder)
    return digest({p.relative_to(folder).as_posix():sha_file(p) for p in sorted(folder.rglob('*'))
                   if p.is_file() and not p.is_symlink() and p.suffix in ('.py','.json') and '__pycache__' not in p.parts})
def previous_for(a,repo):
    if a.reuse:
        d=a.reuse.resolve()
        if (d/repo/'run.json').is_file():d=d/repo
    elif a.cache:
        base=a.cache.resolve()/repo
        if not base.is_dir():return None
        d=next((p for p in sorted(base.iterdir(),key=lambda x:x.lstat().st_mtime_ns,reverse=True) if not p.is_symlink() and (p/'run.json').is_file()),None)
        if not d:return None
    else:return None
    try:
        if not (d/'.code-to-design-output').is_file() or (d/'run.json').is_symlink():return None
        old=read(d/'run.json')
        return (d,old) if old['repo']==repo and old['version']==VERSION else None
    except (OSError,KeyError,ValueError,TypeError):return None
def verified(prev,module):
    if not prev:return False
    d,old=prev
    info=old['modules'].get(module,{})
    if info.get('status') not in ('ran','reused') or not info.get('files'):return False
    for file,check in info['files'].items():
        if not re.fullmatch(r'[\w-]+\.(?:jsonl?|md)',file):return False
        path=d/file
        if path.is_symlink() or not path.is_file() or sha_file(path)!=check:return False
    return True
def state(title,reason,**meta):return dict(status=title,reason=reason,**meta)
def stamp(path,ctx):
    obj=read(path)
    if isinstance(obj,dict):
        obj.update(run_id=ctx['run_id'],repo=ctx['repo'],base=ctx['base'],source=ctx['source'])
        obj.setdefault('target',ctx['target'])
        dump(path,obj)
    return obj
def index(out,run):
    data=run['modules']
    lines=['# Code Insight · 分析概要','',f"运行 `{run['run_id']}`　仓库 `{run['repo']}`　模式 `{run['mode']}`",
           '',f"基线 `{run['base'] or '无'}`（{run['base_mode']}），目标 `{run['source']}`，发布候选 `{run['release'] or '未指定'}`。",
           '',f"目标文件 {run['selected_count']} 个，读入上下文共 {run['source_count']} 个。历史单跑不扫描工作区正文。",'']
    for s in run['summary']:lines.append('- '+s)
    if run['notes']:lines+=['','## 材料与边界','']+['- '+s for s in run['notes']]
    lines+=['','## 运行与产物','','|模块|状态|说明|报告|','|---|---|---|---|']
    for m,x in data.items():
        links=' · '.join('['+p+']('+p+')' for p in x.get('files',{}))
        lines+=['|'+TITLES[m]+'|'+dict(ran='执行',skipped='跳过',reused='复用',degraded='降级')[x['status']]+'|'+x['reason']+'|'+links+'|']
    lines+=['','[运行记录](run.json)']
    if (out/'changes.json').exists():lines+=['','[变更索引](changes.json)']
    if (out/'trace.json').exists():lines+=['','[场景、证据和任务关联](trace.json)']
    lines+=['','仓库内证据用相对路径、符号与行号定位。多仓引用请使用仓库编号加本地编号。所有结论受静态材料限制，未运行被分析工程。']
    (out/'index.md').write_text('\n'.join(lines)+'\n',encoding='utf8')

def execute(a,root,out,run_id):
    # Several analyzers parse the same target. Avoid echoing its source via repeated AST warnings.
    import warnings
    notes=[]
    with warnings.catch_warnings():
        original=warnings.showwarning
        def report(message,category,filename,lineno,file=None,line=None):
            if (category is SyntaxWarning and str(message).startswith("invalid escape sequence")
                    and (filename=="<unknown>" or not Path(filename).is_absolute())):
                if not notes:
                    notes.append("目标 Python 源码解析出现无效转义序列警告，相关字面量需人工核实。")
            else:
                original(message,category,filename,lineno,file,line)
        warnings.showwarning=report
        return _execute(a,root,out,run_id,notes)

def _execute(a,root,out,run_id,note):
    repo='R-'+sha(str(root))[:10]
    plan=list(PLANS[a.mode])
    if a.no_history and 'hotspots' in plan and a.mode=='full':plan.remove('hotspots')
    ctx=collect(a,root,['hotspots'] if a.mode in ('advise','hot-dfx') else plan,run_id,repo)
    prev=previous_for(a,repo)
    out.mkdir(parents=True,exist_ok=True)
    (out/'.code-to-design-output').touch(exist_ok=False)
    mod={m:state('skipped','显式关闭历史' if m=='hotspots' and a.no_history else '本任务无需运行') for m in TITLES}
    summary=[]
    results={}
    params=dict(days=a.days,limit=a.limit,top=a.top,paths=a.path,symbol=a.symbol,scope=a.scope,max_mib=a.max_mib,
                dimensions=a.dimensions,no_history=a.no_history)
    if a.reuse and not prev:note.append('未找到同仓同版可校验的输入报告，按所需模块补采。')
    core_hash=digest({p.name:sha_file(p) for p in HERE.glob('*.py')})
    for name in plan:
        if a.mode in ('advise','hot-dfx') and name in ('quality','dfx'):
            # History is ranked before the static step. Limit work to those files.
            focus=results['hotspots'].get('paths',[])
            if a.mode=='hot-dfx':
                import copy
                local=copy.copy(a)
                local.path=focus or ['__no_hotspot_source__']
                if not any((a.commit,a.range,a.base,a.staged,a.unstaged,a.worktree)):local.scope='all'
                ctx=collect(local,root,['dfx'],run_id,repo,focus=focus)
                if not focus:ctx['changes']=[]
            else:
                ctx=collect(a,root,['quality','hotspots'],run_id,repo)
                if focus:
                    ctx['selected']=[p for p in focus if p in ctx['after'] and match(p,a.path)]
                elif results['hotspots'].get('status')=='unavailable':
                    note.append('无可靠历史，按指定范围做静态建议，未推定热点。')
                else:
                    ctx['selected']=[]
                    note.append('没有入榜对象，跳过无关静态检查。')
        if a.mode=='full' and name=='quality':
            # Static quality covers the requested module, independent of the design delta.
            ctx=dict(ctx,selected=sorted(p for p in ctx['after'] if match(p,a.path)))
        if a.mode=='full' and name=='logs':
            ctx=original
        if name==plan[0]:original=ctx
        package={'design':'code-insight','dfx':'dfx-review','logs':'log-retention'}.get(name,'code-health')
        scripts=skill(package)/'scripts'
        if str(scripts) not in sys.path:sys.path.insert(0,str(scripts))
        if name=='dfx':
            # Only meaningful changes are candidates. Exclusions remain visible in changes.json.
            eval_ctx=dict(ctx,changes=list(ctx['changes']))
            if 'logs' in results:eval_ctx['retention']=results['logs']
        config={'version':VERSION,'core':core_hash,'analyzer':signature(scripts),'repo':repo,
                'target':ctx['target'],'base':ctx['base'],'source':ctx['source'],'release':ctx['release'],
                'paths':a.path,'symbol':a.symbol,'max_mib':a.max_mib,'top':a.top}
        if name=='hotspots':
            # Ranking uses commits only. Working tree and release do not change counts.
            config['base']=ctx['base'] if ctx['history_range'] else None
            config['source']=ctx['target']
            config['release']=None
            config.update(days=a.days,limit=a.limit,no_history=ctx['no_history'],history_range=ctx['history_range'],
                          day=datetime.now(timezone.utc).date().isoformat(),shallow=any('浅克隆' in s for s in ctx['notes']))
        else:
            config.update(scope=a.scope,snapshot=ctx['snapshot'],baseline_hash=ctx['baseline_hash'],selection=digest(ctx['selected']))
        if name=='dfx':
            config.update(rules=signature(skill(package)/'rules'),company=signature(a.rules),dimensions=a.dimensions,
                          controls=digest(eval_ctx['changes']),logs=mod['logs'].get('key'))
        if name=='design':config.update(views=a.mode=='views',logs=mod['logs'].get('key'))
        if name=='advise':config.update(policy=signature(a.policy),hotspots=mod['hotspots'].get('key'),quality=mod['quality'].get('key'))
        key=digest(config);before=set(out.iterdir());t=time.perf_counter()
        prev_info=prev[1].get('modules',{}).get(name,{}) if prev else {}
        reason='首次采集'
        if prev:
            changes=sorted(k for k in config if config[k]!=prev_info.get('inputs',{}).get(k))
            reason=('失效项 '+', '.join(changes)) if changes else '缺少有效产物或校验失败'
        cache_ok=verified(prev,name) if prev and name!='advise' else False
        hit=cache_ok and prev_info.get('key')==key
        status='ran'
        if hit:
            status='reused';reason='版本、范围、输入及证据文件摘要一致'
            for f in prev_info['files']:
                target=out/f
                if target.exists():raise ValueError('报告文件冲突。')
                shutil.copyfile(prev[0]/f,target)
                if target.suffix=='.json':stamp(target,ctx)
                elif target.suffix=='.md':
                    body=target.read_text('utf8').replace(prev[1]['run_id'],run_id)
                    target.write_text(body,encoding='utf8')
            result=read(out/dict(design='inventory.json',hotspots='hotspots.json',dfx='dfx.json',logs='log-retention.json',quality='code-health.json')[name])
        elif name=='design':
            from design_v2 import build
            prior=prev_info.get('inputs',{})
            same=cache_ok and all(config[k]==prior.get(k) for k in ('core','analyzer','repo','symbol'))
            result=build(ctx,out,a.mode=='views',prev[0] if same else None,results.get('logs'))
            if result['reused_files']:reason+='，复用 '+str(result['reused_files'])+' 个文件的解析记录'
        elif name=='dfx':
            import dfx
            result=dfx.review(eval_ctx,out,a.dimensions,a.rules)
        elif name=='logs':
            import scan_logs
            data=ctx['after']
            if a.path or a.symbol:
                data={p:v for p,v in data.items() if p in ctx['selected'] or re.search(r'logback|log4j|logrotate|application[.-]|docker|compose|fluent|filebeat|daemon\.json|kubelet|loki|journald|ilm|promtail|\.conf$',p,re.I)}
            result=scan_logs.review(dict(ctx,after=data),out)
        else:
            import quality
            if name=='hotspots':result=quality.hotspots(ctx,out)
            elif name=='quality':result=quality.static(ctx,out)
            else:
                result=quality.advise(ctx,out,results.get('hotspots'),results.get('quality'),a.policy)
                reason='按当前策略重新评估，未执行重构'
        if name=='hotspots':
            if result.get('status') in ('unavailable','partial'):
                status='degraded';reason+='，历史不可用或部分覆盖，详见热点报告'
            summary.append('扩展榜 '+str(len(result['growth']))+' 项，存量榜 '+str(len(result['edits']))+' 项。共同修改需核实是否属成套变更。')
        elif name=='dfx':
            summ=result['summary']
            summary.append('DFx 共 '+str(summ['total'])+' 个场景检查项，未知 '+str(summ['unknown'])+' 项。优先核对 [增量判定与证据](dfx.md)。')
        elif name=='quality':summary.append('静态疑点 '+str(len(result['issues']))+' 项，需排除合理的职责分离。')
        elif name=='logs':summary.append('留存相关记录 '+str(len(result['findings']))+' 项，应用轮转和远端保留分别确认。')
        elif name=='design':
            summary.append('设计证据 '+str(result['total'])+' 条。图表为静态候选，运行命令 check 核对结构，再由助手核实业务语义。')
            if result['skipped']:note.append('解析降级 '+str(len(result['skipped']))+' 项，见 inventory.json。')
        elif name=='advise':summary.append('建议任务 '+str(len(result['tasks']))+' 项。收益为待验证目标，未执行变更。')
        results[name]=result
        files={}
        for f in sorted(set(out.iterdir())-before):
            if f.suffix=='.json':stamp(f,ctx)
            files[f.name]=sha_file(f)
        mod[name]=state(status,reason,inputs=config,key=key,files=files,seconds=round(time.perf_counter()-t,4))
    if 'dfx' in plan or 'design' in plan:
        dump(out/'changes.json',dict(version=VERSION,run_id=run_id,repo=repo,base=ctx['base'],target=ctx['target'],source=ctx['source'],
             mode=ctx['mode'],changes=[dict(c,added=[],removed=[],line_count=len(c['added'])) if c['kind']=='snapshot' else c for c in ctx['changes']]))
    run={k:ctx.get(k) for k in ('run_id','repo','head','branch','base','target','base_mode','source','release','snapshot','history_range','excluded','state')}
    run.update(version=VERSION,mode=a.mode,comparison=ctx['mode'],modules=mod,parameters=params,source_count=len(ctx['after']),
        selected_count=len(ctx.get('selected') or []),notes=list(dict.fromkeys(ctx['notes']+note)),summary=summary,
        generated=datetime.now(timezone.utc).isoformat(),cache_from=prev[1]['run_id'] if prev else None,
        worktree='工作区读取并记录内容摘要' if ctx['source']=='WORKTREE' and ctx['mode']!='history' else '未读取工作区正文')
    if 'advise' in results or 'design' in results or 'dfx' in results:
        # Join by exact local path + fully-qualified symbol, never by name across repositories.
        rows=collections.defaultdict(lambda:collections.defaultdict(list))
        for e in results.get('design',{}).get('scenarios',[]):
            rows[e['id']]['interfaces'].append(e['interface_id'])
            rows[e['id']]['design_evidence'].extend(e['evidence_ids'])
        for c in results.get('dfx',{}).get('checks',[]):
            r=rows[c['scenario_id']]
            r['checks'].append(c['id']);r['changes'].extend(c['change_ids'])
            if c.get('issue_id'):r['findings'].append(c['issue_id'])
        for task in results.get('advise',{}).get('tasks',[]):
            item=rows[task['scenario_id']]
            item['tasks'].append(task['id']);item['quality'].append(task['issue_id'])
        dump(out/'trace.json',dict(run_id=run_id,repo=repo,version=VERSION,
             scenarios=[dict(id=k,**{key:sorted(set(v)) for key,v in items.items()}) for k,items in rows.items()]))
    run['auxiliary']={f.name:sha_file(f) for f in (out/'trace.json',out/'changes.json') if f.is_file()}
    run['index_hash']=ctx.get('index_hash')
    from swarm_plan import SCHEMA
    run['review']=dict(schema=SCHEMA,strategy=a.strategy,concurrency=a.concurrency,host_slots=a.host_slots,explain=a.explain)
    run['collection_member']=len(a.root)>1
    dump(out/'run.json',run)
    index(out,run)
    if a.cache:
        parent=a.cache.resolve()/repo
        parent.mkdir(parents=True,exist_ok=True)
        if parent.is_symlink():raise ValueError('缓存目录不能为链接。')
        dst=parent/run_id
        shutil.copytree(out,dst)
    return run

def main(default=None):
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf8", errors="replace")
    from validate import tools
    if len(sys.argv)>1 and sys.argv[1] in ('check','page','merge'):return tools(sys.argv[1:])
    if len(sys.argv)>1 and sys.argv[1]=='swarm':
        from swarm import cli
        return cli(sys.argv[2:])
    available=list(PLANS) if BUNDLED else ({'code-insight':['design','views'],'dfx-review':['dfx','hot-dfx']}.get(PARENT.name,[NAMES[PARENT.name]]))
    a=parse(default or ('full' if BUNDLED else available[0]),available)
    run_id=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-')+uuid.uuid4().hex[:8]
    out=a.out or Path.cwd()/'insight-reports'/run_id
    if a.out is None and any(out.is_relative_to(r) for r in a.root):
        out=Path.home()/'code-insight-reports'/run_id
    if out.is_symlink() or (out.exists() and (not out.is_dir() or any(out.iterdir()))):raise ValueError('请指定新的空报告目录，保留已有内容。')
    out=out.resolve()
    for root in a.root:
        # install.py --project --scan targets the assistant's own installation workspace.
        installer_scan=(HERE.is_relative_to(root) and out.parent==root/'docs'/'reverse-design'
                        and a.strategy=='serial' and not a.host_slots)
        if out==root or out in root.parents or (root in out.parents and not installer_scan):
            raise ValueError('报告目录必须在业务工程之外。')
        if a.cache and (a.cache.resolve()==root or root in a.cache.resolve().parents or a.cache.resolve()==out or out in a.cache.resolve().parents):
            raise ValueError('缓存目录须独立于工程和本次报告。')
    if a.cache and a.cache.is_symlink():raise ValueError('缓存目录不能为链接。')
    if len(a.root)==1:
        run=execute(a,a.root[0],out,run_id)
    else:
        from validate import combine
        out.mkdir(parents=True,exist_ok=True)
        (out/'.code-to-design-output').touch()
        runs=[]
        for root in a.root:
            d=out/('R-'+sha(str(root))[:10])
            execute(a,root,d,run_id)
            runs.append(d)
        combine(runs,out,copy=False)
    from swarm import prepare
    review=prepare(out)
    print(json.dumps(dict(run_id=run_id,out=str(out),mode=a.mode,repositories=len(a.root),review=review),ensure_ascii=False))
