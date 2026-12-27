"""Produce a bounded draft, leaving intent and dynamic behavior for the agent."""
import re
from pathlib import PurePosixPath

def esc(x):
    return str(x).replace('&','&amp;').replace('|','&#124;').replace('<','&lt;').replace('>','&gt;').replace('`','&#96;').replace('[','&#91;').replace('\n',' ').replace('\r',' ')

def label(x):
    return (re.sub(r'[^ \w./-]','_',str(x))[:58] or 'unknown').strip() or 'unknown'

def ident(x):
    val=re.sub('[^A-Za-z0-9_]','_',str(x))[:52]
    return val if val and val[0].isalpha() and val.lower() not in {'end','style','class','direction','pk','uk','fk'} else 'T_'+val

def draft(m,refs):
    current=m.get("version")=="2.0.0"
    ctx=m['context']; changes=ctx['changes']
    lines=['# '+esc(m['project'])+' · 逆向设计初稿','',
           '> 自动静态分析，尚需助手回读源码。以下是候选关系和源码顺序，不能据此断言实际调用顺序、设计动机、环境配置或测试通过。','',
           '## 1 范围与设计思路','',f"当前版本 `{ctx['head'] or '目录快照'}`，比较目标 `{ctx['base'] or '未指定'}`。"
           f"读取 {len(m['files'])} 个文件，记录 {m['total']} 条索引，跳过或解析不完整 {len(m['skipped'])} 项。",'',
           '变更优先，完整扫描用于追踪上下游。' if changes else '分析可见目录快照。','']
    lines.extend('- '+esc(n) for n in ctx['notes'])
    if changes:
        lines+=['','变更清单节选（A 新增、M 修改、D 删除、? 未跟踪）。','']
        lines.extend('- '+esc(code)+' · '+esc(path) for path,code in list(changes.items())[:35])
    lines+=['','设计原因待结合需求、测试与历史说明核实。候选截取展示，完整材料见 `inventory.json` 和 `evidence.jsonl`。','']
    def table(kinds,limit=24):
        rows=[r for k in kinds for r in refs.get(k,[])[:limit] if k!='field' or r.get('source')=='DDL' or '映射' in r['detail'] or 'SQLAlchemy' in r['detail']]
        if not rows:
            lines.extend(['当前范围未检出对应声明，需回查框架装配和外部配置。','']); return
        lines.extend(['| 证据 | 位置 | 所属符号 | 条目 | 说明 |','|---|---|---|---|---|'])
        for r in rows:
            loc=r['path']+':'+str(r['line'])
            val=(r.get('verb','')+' '+r.get('route','')).strip() or r['name']
            lines.append('| '+' | '.join(map(esc,[r['id'],loc,r['owner'],val,r['detail']]))+' |')
        lines.append('')
    def plot(header,body,rows):
        if not body:
            lines.extend(['当前范围证据不足，暂不画图。','']); return
        lines.extend(['```mermaid',header]+['    '+z for z in body]+['```','',
          '图中依据 '+'、'.join(dict.fromkeys(r['id'] for r in rows))+'。',''])
    lines.extend(['## 2 接口与业务场景','','### HTTP 入口、外呼与异步任务',''])
    table(('endpoint','external','job','event'))
    entries=refs['endpoint']+refs['job']+refs['event']
    lines+=['## 3 架构 4+1','','### 逻辑视图','','核心类型候选。仅连接能在本图内唯一识别的显式基类及 Java 成员依赖。','']
    types=refs['type'][:12]; names=[r['name'] for r in types]
    edges=['class C%d["%s"]'%(i,label(r['name'])) for i,r in enumerate(types)]
    for i,r in enumerate(types):
        for base in r.get('bases',[]):
            key=base.split('.')[-1]
            if names.count(key)==1 and key!=r['name']: edges.append('C%d <|-- C%d'%(names.index(key),i))
    type_evidence=list(types)
    for dep in refs['dependency']:
        if '字段持有' in dep['detail'] and names.count(dep['owner'])==1 and names.count(dep['name'])==1:
            edges.append('C%d --> C%d'%(names.index(dep['owner']),names.index(dep['name'])))
            type_evidence.append(dep)
    if current:
        for dep in refs['dependency']:
            if len(edges)>=16:break
            if '字段持有' in dep['detail'] and names.count(dep['owner'])==1 and dep['name'] not in names:
                i=len(type_evidence)
                edges.append('class D%d["%s"]'%(i,label(dep['name'])))
                edges.append('C%d --> D%d : field'%(names.index(dep['owner']),i))
                type_evidence.append(dep)
    plot('classDiagram',edges,type_evidence)
    lines+=['### 开发视图','','图示文件归属。目录层级不能直接证明运行时依赖。','']
    modules={}
    for r in entries+refs['build']+types+refs['query']:
        file=PurePosixPath(r['path'])
        modules.setdefault(str(file),r)
    subset=list(modules.values())[:5 if current else 8]
    folders=list(dict.fromkeys(PurePosixPath(r['path']).parent for r in subset))
    plot('flowchart TD',['M%d["%s"] --> F%d["%s"]'%(folders.index(PurePosixPath(r['path']).parent),label(PurePosixPath(r['path']).parent),i,label(PurePosixPath(r['path']).name)) for i,r in enumerate(subset)],subset)
    table(('build','dependency'),8)
    lines+=['### 过程视图','','单入口的直接调用候选，按源码位置排列。不同分支可能互斥，需核对代理和事务边界。','']
    key=lambda r:(r['path'],r['owner'] or r['name'])
    calls={}
    for r in refs['call']: calls.setdefault(key(r),[]).append(r)
    first=next((e for e in entries if key(e) in calls),entries[0] if entries else None)
    seq=[]; used=[]
    if first:
        used=[first]+calls.get(key(first),[])[:6]
        seq=['participant A as 入口触发方','participant B as '+label(key(first)[1])]
        if len(used)>1:seq+=['participant C as 被调符号']
        seq+=['A->>B: '+label(first.get('verb','')+' '+first.get('route',first['name']))]
        seq+=['B->>C: '+label(r['name']) for r in used[1:]]
    if first and current:
        selected=[r for r in calls.get(key(first),[]) if re.search('download|upload|save|insert|update|delete|select|submit|request|connect|post|publish|record|send|create|read|write|query|execute|register|confirm',r['name'],re.I)][:8]
        if selected:
            seq=seq[:4]
            used=[first]+selected
            seq+=['B->>C: '+label(r['name']) for r in selected]
        errors=[r for r in refs['exception'] if key(r)==key(first)][:3]
        if errors:
            seq+=['opt 异常路径待核实']+['Note over B: '+label(r['detail']+' '+r['name']) for r in errors]+['end']
            used+=errors
    plot('sequenceDiagram',seq,used)
    lines+=['### 物理视图','','部署声明与所属文件。机器数量、连通性和运行状态待核实。','']
    deploy=refs['deploy'][:5 if current else 9]
    sources=list(dict.fromkeys(r['path'] for r in deploy))
    plot('flowchart TD',['R%d["%s"] --> U%d["%s"]'%(sources.index(r['path']),label(PurePosixPath(r['path']).name),i,label(r['name'])) for i,r in enumerate(deploy)],deploy)
    lines+=['### 场景视图（+1）','','入口与处理函数映射。返回值、失败补偿与业务终态需从代码补齐。','']
    subset=entries[:7]
    if current:
        graph=[];support=[]
        for i,r in enumerate(subset[:3]):
            trigger={'job':'调度触发','event':'事件或异步触发'}.get(r['kind'],r.get('verb','')+' '+r.get('route',r['name']))
            graph+=['S%d["%s"] --> H%d["%s"]'%(i,label(trigger),i,label(key(r)[1]))]
            support.append(r)
            actions=[c for c in calls.get(key(r),[]) if re.search(r'upload|download|send|save|register|post|write|confirm|query|publish|execute',c['name'],re.I)][:2]
            failures=[c for c in refs['exception'] if key(c)==key(r)][:2]
            if actions:graph+=['H%d --> X%d["%s"]'%(i,i,label(' / '.join(c['name'] for c in actions)))]
            if failures:graph+=['H%d -.-> Y%d["%s"]'%(i,i,label('异常 '+ ' / '.join(c['name'] for c in failures)))]
            support+=actions+failures
        plot('flowchart TD',graph,support)
    else:
        plot('flowchart TD',['S%d["%s"] --> H%d["%s"]'%(i,label(r.get('verb','')+' '+r.get('route',r['name'])),i,label(key(r)[1])) for i,r in enumerate(subset)],subset)
    lines+=['## 4 异常与恢复','','核实原始异常、转换位置、对外结果、部分提交和幂等策略。','']
    table(('exception',))
    lines+=['## 5 数据设计','','仅展示建表声明。若有 ALTER、DROP、多套方言或同名表，按迁移顺序重新构造终态。','']
    tables=[r for r in refs['table'] if r['owner']=='DDL'][:9]
    keys={r['name'] for r in tables}
    relations=[r for r in refs['relation'] if r['target'] in keys and r['owner'] in keys]
    if tables:
        items=[];fields_used=[]
        for r in tables:
            items.append(ident(r['name'])+' {')
            fields=[f for f in refs['field'] if f['owner']==r['name'] and f.get('source')=='DDL'][:12]
            fields_used.extend(fields)
            items+=['    '+ident(f['dtype'].split('(')[0])+' '+ident(f['name'])+(' PK' if 'PRIMARY KEY' in f['detail'] else '') for f in fields]
            items+=['}']
        # Use flowchart for FK arrows when nullability and uniqueness are unverified.
        if all('{\n}' not in x for x in ['\n'.join(items)]):
            # Only infer 1:0..1 for a simple FK that is also the sole inline PK.
            supported=[]
            for fk in relations:
                if any(f['owner']==fk['owner'] and f['name']==fk['name'] and 'PRIMARY KEY' in f['detail'] for f in fields_used):
                    items.append(ident(fk['target'])+' ||--o| '+ident(fk['owner'])+' : '+ident(fk['name']))
                    supported.append(fk)
            plot('erDiagram',items,tables+supported)
        if relations:
            lines+=['外键方向如下。唯一性和可空性需结合约束复核。','']
            plot('flowchart TD',[f'{ident(r["owner"])}["{label(r["owner"])}"] -->|{label(r["name"])}| {ident(r["target"])}["{label(r["target"])}"]' for r in relations[:16]],relations[:16])
    table(('table','field','index','relation','query','migration'),16)
    lines+=['## 6 DFx 与日志老化','','下列配置键及注解仅是定位线索，尚未核实运行效果。','']
    table(('dfx',),32)
    lines+=['日志专项 · '+esc(m['logs']['status'])+'。','']
    if 'summary' in m['logs']:
        lines+=['[日志老化专项分析](log-retention.md) · '+str(m['logs']['summary']['findings'])+' 条候选。','']
    lines+=['## 7 验证与缺口','',f"识别测试定义 {m['counts'].get('test',0)} 条，未执行目标工程。请按场景补齐测试映射。",'']
    lines+=['- '+esc(x['path'])+' · '+esc(x['reason']) for x in m['skipped'][:30]]
    lines+=['','## 8 代码质量与重构方向','',esc(m['health']['status']),'']
    if 'summary' in m['health']:
        status=m['health']['summary']
        lines+=['[体检候选和热点](code-health.md) · '+str(status.get('issues',0))+' 项静态线索，历史状态 '+str(status.get('history'))+'。详查根因和收益后另写重构建议。','']
    return '\n'.join(lines)+'\n'
