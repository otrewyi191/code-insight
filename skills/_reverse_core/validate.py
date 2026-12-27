"""Read-only report validation, paged query and multi-repository collation."""
from pathlib import Path
import json
import re
import argparse
import shutil
import itertools
from snapshot import sha
from route import VERSION

def load(path):return json.loads(path.read_text('utf8'))
def require(ok,msg):
    if not ok:raise ValueError(msg)
def check(d,review=True):
    require(not d.is_symlink() and not any(p.is_symlink() for p in d.iterdir()),'报告中存在链接')
    if (d/'collection.json').is_file():
        col=load(d/'collection.json')
        for entry in col['reports']:
            require(re.fullmatch(r'R-[a-f0-9]+(?:-[0-9]+)?',entry['dir']) and not (d/entry['dir']).is_symlink(),'子报告目录异常')
            check(d/entry['dir'])
        from swarm import verify
        if review:verify(d, col.get('review',False))
        return {'reports':len(col['reports'])}
    r=load(d/'run.json')
    require(r['version']==VERSION,'报告版本不符')
    require(set(r['modules'])=={'logs','dfx','design','quality','hotspots','advise'},'模块不完整')
    count=0
    for m,x in r['modules'].items():
        require(x['status'] in ('ran','degraded','reused','skipped'),'模块状态不合法')
        for k,h in x.get('files',{}).items():
            require(re.fullmatch(r'[\w-]+\.(?:jsonl?|md)',k) and not (d/k).is_symlink() and (d/k).is_file(),'模块文件缺失')
            require(sha((d/k).read_bytes())==h,'产物摘要已变化 '+k)
    for f in d.glob('*.json'):
        obj=load(f)
        if isinstance(obj,dict):require(obj['run_id']==r['run_id'] and obj['repo']==r['repo'],'运行标识不一致 '+f.name)
    for name,h in r.get('auxiliary',{}).items():
        require(name in ('trace.json','changes.json') and sha((d/name).read_bytes())==h,'索引变化')
    if (d/'changes.json').exists():
        changes=load(d/'changes.json')['changes']
        ids={c['id'] for c in changes}
        require(len(ids)==len(changes),'变更编号重复')
    if (d/'dfx.json').exists():
        data=load(d/'dfx.json');seen=set();dfx_refs=set(data['evidence'])
        require(len(data['checks'])==data['summary']['total'],'判定总数不一致')
        for c in data['checks']:
            key=(c['rule_id'],c['scenario_id'])
            require(key not in seen,'场景规则重复')
            seen.add(key)
            require(c['status'] in ['已满足','部分满足','未满足','不适用','证据不足，待确认'],'不支持的判定')
            require(set(c['change_ids'])<=ids,'判定引用未知变更')
            for k in ('evidence_ids','support_ids','counter_ids'):
                require(set(c.get(k,[]))<=dfx_refs,'判定证据不存在')
            require(c['evidence_ids'] and c.get('attribution') and c.get('confidence'),'判定缺少证据或归因')
        for e in data['evidence'].values():
            require(e.get('path') and e.get('line',0)>=1 and e.get('version'),'证据缺少版本或位置')
    if (d/'hotspots.json').exists():
        hot=load(d/'hotspots.json');ev={e['id'] for e in hot['evidence']}
        for k in ('growth','edits'):
            for item in hot[k]:
                require(set(item[k]['evidence_ids'])<=ev and item[k]['count']>0,'热点计数或证据不一致')
    if (d/'code-health.json').exists():
        obj=load(d/'code-health.json');ev={e['id'] for e in obj['evidence']}
        for issue in obj['issues']:require(set(issue['evidence_ids'])<=ev,'静态证据不存在')
    if (d/'refactor-tasks.json').exists():
        tasks=load(d/'refactor-tasks.json')['tasks']
        require(len({x.get('id',x.get('task_id')) for x in tasks})==len(tasks),'任务编号重复')
        task_refs={x['id'] for x in obj['evidence']}
        if (d/'hotspots.json').is_file():task_refs.update(x['id'] for x in hot['evidence'])
        for t in tasks:
            require(t.get('priority') in ('P0','P1','P2','P3'),'任务优先级无效')
            require(set(t['evidence_ids'])<=task_refs and t['issue_id'] in {x['id'] for x in obj['issues']},'任务引用无效')
            require(t['execution_allowed'] is False and {'baseline','target','method'}<=set(t['metric']),'任务口径不完整')
            require(not t['change_ids'] or set(t['change_ids'])<=ids,'任务引用未知变更')
    evidence=set()
    if (d/'inventory.json').exists():
        with (d/'evidence.jsonl').open(encoding='utf8') as f:
            for row in f:
                e=json.loads(row)
                require(e['id'] not in evidence and e['line']>0,'设计证据重复或行号错误')
                evidence.add(e['id'])
        require(len(evidence)==load(d/'inventory.json')['total'],'设计证据总数不符')
    for m in d.glob('*.md'):
        body=m.read_text('utf8')
        require(len(re.findall(r'^```',body,re.M))%2==0,'代码围栏未闭合 '+m.name)
        for link in re.findall(r'\[[^\]\n]*\]\(([^)\n]+)\)',body):
            if link.startswith(('#','http://','https://')):continue
            path=(d/link.split('#')[0]).resolve()
            require(d.resolve() in path.parents and path.exists(),'本地链接缺失 '+m.name)
        if m.name in ('views.md','design-draft.md','design.md'):
            require(set(re.findall(r'\bE\d{6,}\b',body))<=evidence,'设计证据编号不存在')
        for graph in re.findall(r'(?ms)^```mermaid\s*\n(.*?)^```',body):
            g=graph.strip().splitlines()
            require(len(g)>1 and g[0].split()[0] in ('graph','flowchart','classDiagram','sequenceDiagram','erDiagram','stateDiagram-v2','stateDiagram','C4Context'),'图类型或结构异常')
            require(graph.count('[')==graph.count(']') and graph.count('{')==graph.count('}'),'图内括号不平衡')
            count+=1
    from swarm import verify
    if review:verify(d, 'review' in r and not r.get('collection_member') and
           (r['mode']!='hotspots' or r['review']['explain']))
    return dict(status='ok',run_id=r['run_id'],diagrams=count,level='JSON、关联、摘要、相对链接、图形结构。未执行渲染或业务验证')
def combine(dirs,out,copy=True):
    if copy:
        require(not out.exists(),'合并目录须不存在')
        out.mkdir(parents=True)
        (out/'.code-to-design-output').touch()
    records=[];seen=set()
    lines=['# Code Insight · 多仓与模块汇总','','同仓不同范围可能重叠。保留各自基线和计量单位，不直接相加。跨仓请用协议、地址、路径或主题、字段及调用证据认定依赖。','',
           '|来源与证据前缀|模式|基线|内容|','|---|---|---|---|']
    for folder in dirs:
        check(folder)
        r=load(folder/'run.json')
        repo=r['repo']
        require(re.fullmatch(r'R-[a-f0-9]+',repo),'仓库标识不合法')
        key=repo
        while key in seen:key=repo+'-'+str(len(seen)+1) if repo+'-'+str(len(seen)+1) not in seen else repo+'-'+str(len(seen)+2)
        seen.add(key)
        if copy:
            dest=out/key;dest.mkdir()
            for f in folder.iterdir():
                if f.is_file() and not f.is_symlink() and (f.suffix in ('.md','.json','.jsonl') or f.name=='.code-to-design-output'):shutil.copyfile(f,dest/f.name)
            if (folder/'swarm').is_dir():shutil.copytree(folder/'swarm',dest/'swarm')
        records.append(dict(repo=repo,run_id=r['run_id'],dir=key,summary=r['summary'],scope=r['parameters']))
        lines.append(f"|[{key}]({key}/index.md)|{r['mode']}|{r['base'] or '快照'}|{' '.join(r['summary']).replace('(dfx.md)','('+key+'/dfx.md)')}|")
    (out/'index.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
    (out/'collection.json').write_text(json.dumps(dict(version=VERSION,reports=records,review=not copy),ensure_ascii=False,indent=2),encoding='utf8')
def tools(argv):
    p=argparse.ArgumentParser()
    p.add_argument('command',choices=['page','check','merge'])
    p.add_argument('report',nargs='+',type=Path)
    p.add_argument('--out',type=Path)
    p.add_argument('--field',default='checks')
    p.add_argument('--offset',type=int,default=0)
    p.add_argument('--limit',type=int,default=30)
    p.add_argument('--match',default='')
    a=p.parse_args(argv)
    source=a.report[0]
    if a.command=='check':
        for d in a.report:print(json.dumps(check(d),ensure_ascii=False))
    elif a.command=='merge':
        require(a.out,'请指定 --out')
        combine(a.report,a.out)
    else:
        require(a.offset>=0 and 0<a.limit<=1000,'页大小须为 1 至 1000')
        if source.suffix=='.jsonl':values=(json.loads(l) for l in source.open(encoding='utf8'))
        else:
            obj=load(source)
            for key in a.field.split('.'):obj=obj[key]
            values=({k:v} for k,v in obj.items()) if isinstance(obj,dict) else iter(obj)
        count=0
        for v in values:
            line=json.dumps(v,ensure_ascii=False)
            if a.match.casefold() not in line.casefold():continue
            count+=1
            if count>a.offset+a.limit:break
            if count>a.offset:print(line)
        print(json.dumps(dict(has_more=count>a.offset+a.limit,next_offset=a.offset+a.limit if count>a.offset+a.limit else None)))
