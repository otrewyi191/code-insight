"""Incremental design extraction. Use the v1 AST, Java tokens, DDL and Mermaid generator."""
from collections import defaultdict,Counter
import hashlib
from contextlib import ExitStack
import json
import re
from pathlib import Path
import java_scan,python_scan,storage,report
from snapshot import sha,digest,locations

def relevant(ctx):
    focus=set(ctx['selected'])
    paths={p:'范围内' for p in focus}
    if not focus or len(focus)==len(ctx['after']):return paths
    # One-hop resolution. Never assert runtime edges from a lexical match.
    words=set();decl=set();tables=set();routes=set()
    for p in focus:
        body=ctx['after'][p]
        words.update(re.findall(r'\b[A-Z][A-Za-z0-9_]{3,}\b|(?<=import )\w+|(?<=from )\w+',body))
        decl.add(Path(p).stem)
        tables.update(x.lower() for x in re.findall(r'(?i)\b(?:table|from|join|into|update)\s+(\w+)',body))
        routes.update(re.findall(r'(?i)https?://[^/"\s]+(/[-\w/]+)',body))
    for p,body in ctx['after'].items():
        if p in paths:continue
        file=Path(p)
        if file.suffix in ('.java','.py'):
            if file.stem in words or decl.intersection(re.findall(r'\b[A-Za-z_]\w+\b',body)):
                paths[p]='符号引用候选'
            elif routes and any(r in body for r in routes):paths[p]='跨端契约候选，尚需核对协议、地址与字段'
            elif re.search(r'@(?:Aspect|RestControllerAdvice|ControllerAdvice|ExceptionHandler)\b',body):
                paths[p]='公共机制，装配范围待核'
        elif file.suffix=='.sql' and any(x.lower() in tables for x in re.findall(r'(?i)\bTABLE\s+(\w+)',body)):
            paths[p]='同表声明与迁移'
        elif re.search('compose|dockerfile|application[.-]|logback|log4j|deployment',p,re.I):
            paths[p]='配置和部署上下文'
    return paths

def supplemental(path,text):
    if not path.endswith(('.py','.java','.proto')):return []
    rows=[]
    for n,line in enumerate(text.splitlines(),1):
        s=line.strip()
        if s.startswith(('//','#','*','/*')):continue
        key=re.search(r'\b(?:status_code\s*=|status\s*\(|sendError\s*\(|abort\s*\(|HttpStatus\.)([1-5][0-9]{2}|[A-Z_]{4,})\b',s)
        if key:rows.append(dict(kind='response',name=key[1],line=n,owner='',detail='响应码线索，需核实异常映射与返回路径'))
        rpc=re.search(r'\brpc\s+(\w+)\s*\(\s*(\w+)\s*\)\s*returns\s*\(\s*(\w+)',s)
        if rpc:rows.append(dict(kind='event',name=rpc[1],line=n,owner=rpc[1],detail='RPC 声明 '+rpc[2]+' → '+rpc[3]))
        if re.search(r'\b(?:if|elif|case)\b',s) and re.match(r'(?:}\s*)?(?:else\s+)?(?:if|elif|case)\b',s):
            behavior='提前返回' if re.search(r'\breturn\b',s) else '异常' if re.search(r'\b(?:raise|throw)\b',s) else '需回读分支体'
            rows.append(dict(kind='decision',name='条件分支',line=n,owner='',detail=behavior))
    return rows

def previous_index(previous,ctx):
    """Load only the byte index. The caller also checks the entire report's digests."""
    if not previous:
        return {}
    try:
        meta=previous/'inventory.json'
        data=previous/'evidence.jsonl'
        if not all(p.is_file() and not p.is_symlink() for p in (meta,data)):
            return {}
        inv=json.loads(meta.read_text('utf8'))
        if inv['repo']!=ctx['repo'] or inv.get('version')!='2.0.0':
            return {}
        failed={v['path'] for v in inv['skipped']}
        return {entry['path']:entry for entry in inv['files'] if entry['path'] not in failed}
    except (OSError,KeyError,ValueError,TypeError,AttributeError,RecursionError):
        return {}


def previous_rows(entry,f,path,ctx,symbol):
    """A damaged or scope-mismatched block is reparsed in full. Never reuse a partial file."""
    if not entry or not f or entry.get('sha256')!=ctx['hashes'][path] or entry.get('indexed_symbol')!=symbol:
        return None
    try:
        start,stop,first,last=(entry[k] for k in ('byte_start','byte_end','first','last'))
        if not all(type(n) is int for n in (start,stop,first,last)) or start<0 or stop<=start or first<1 or last<first:
            return None
        f.seek(start)
        rows=[]
        checksum=hashlib.sha256()
        for number in range(first,last+1):
            raw=f.readline()
            if not raw.endswith(b'\n') or f.tell()>stop:
                return None
            row=json.loads(raw)
            if (row['path']!=path or row['repo']!=ctx['repo'] or row['id']!='E%06d'%number or
                type(row['line']) is not int or row['line']<=0 or
                any(k not in row for k in ('kind','name','owner','detail'))):
                return None
            checksum.update(raw)
            rows.append(row)
        return rows if f.tell()==stop and checksum.hexdigest()==entry['evidence_sha256'] else None
    except (OSError,KeyError,ValueError,TypeError,OverflowError,RecursionError):
        return None



def build(ctx,out,views=False,previous=None,logs=None):
    paths=relevant(ctx)
    prev=previous_index(previous,ctx)
    reused=0
    skipped=[];files=[];refs=defaultdict(list);counts=Counter();high=Counter()
    codes={c['path']:dict(add='A',modify='M',delete='D',rename='R',format='F')[c['kind']] for c in ctx['changes'] if c['kind']!='snapshot'}
    qid=0
    selected=set(ctx['selected'])
    with ExitStack() as stack:
        stream=stack.enter_context((out/'evidence.jsonl').open('wb'))
        old=None
        if prev:
            try:
                old=stack.enter_context((previous/'evidence.jsonl').open('rb'))
            except OSError:
                prev={}

        for p in sorted(paths,key=lambda x:(x not in selected,x)):
            ext=Path(p).suffix
            text=ctx['after'][p]
            symbol=ctx.get('symbol') if p in selected else None
            rows=previous_rows(prev.get(p),old,p,ctx,symbol)
            if rows:
                reused+=1
            if not rows:
                try:
                    scan={'.py':python_scan.scan,'.java':java_scan.scan}.get(ext,storage.other)
                    rows=scan(p,text)+supplemental(p,text)
                except Exception as ex:
                    rows=[]
                    skipped.append(dict(path=p,reason=type(ex).__name__,line=getattr(ex,'lineno',None)))
                if not rows:rows=[dict(kind='file',name=Path(p).name,line=1,owner='',detail='仅定位文件，待核实')]
            allowed=locations(p,text,ctx['symbol']) if ctx['symbol'] and p in selected else None
            first=qid+1
            start=stream.tell()
            checksum=hashlib.sha256()
            for r in sorted(rows,key=lambda z:z['line']):
                if allowed is not None and r['line'] not in allowed and r['kind'] not in ('type','dependency'):continue
                qid+=1
                kind=r['kind'];counts[kind]+=1
                if p in selected:high[kind]+=1
                r.update(id='E%06d'%qid,path=p,change=codes.get(p,'-'),repo=ctx['repo'],version=ctx['source'])
                raw=(json.dumps(r,ensure_ascii=False,separators=(',',':'))+'\n').encode('utf8')
                stream.write(raw)
                checksum.update(raw)
                if len(refs[kind])<450 and kind not in ('file','test'):refs[kind].append(r)
            files.append(dict(path=p,sha256=ctx['hashes'][p],type=ext,size=len(text.encode()),first=first,last=qid,
                              indexed_symbol=symbol,byte_start=start,byte_end=stream.tell(),evidence_sha256=checksum.hexdigest(),
                              change=codes.get(p,'-'),reason=paths[p]))
    run=dict(version='2.0.0',repo=ctx['repo'],project=ctx['repo'],run_id=ctx['run_id'],counts=counts,focus_counts=high,total=qid,
             context=dict(changes=codes,head=ctx['target'],base=ctx['base'],scope=ctx['mode'],notes=ctx['notes']),
             skipped=skipped,files=files,reused_files=reused,logs=dict(status='专项未启用'),health=dict(status='参见运行索引'))
    if logs:run['logs']=dict(status='同次扫描复用',summary=logs['summary'])
    for r in list(refs['dfx']):
        if r['name']=='Async' and r['owner'] and not any(x['path']==r['path'] and x['owner']==r['owner'] for x in refs['event']):
            refs['event'].append(dict(r,kind='event',detail='异步入口候选，需核对调用者与代理'))
    initial=report.draft(run,refs).replace('变更优先，完整扫描用于追踪上下游。','按变更与一跳关联上下文展开。')
    overview=initial.split('## 3 架构 4+1')[1].split('## 4 异常')[0]
    if views:
        (out/'views.md').write_text('# 4+1 视图 · 静态候选\n\n图仅通过结构检查。需回读声明、调用方和部署文件。\n'+overview,encoding='utf8')
    else:
        scenarios=[]
        by_owner=defaultdict(list);by_file=defaultdict(list)
        for k in ('call','query','external','exception','dfx','decision','response'):
            for r in refs[k]:
                if r['owner']:by_owner[r['path'],r['owner']].append(r)
                else:by_file[r['path']].append(r)
        lines=['## 入口与场景追踪','','逐项回读业务规则、调用结果与失败终态。源码顺序可能包含互斥路径。','']
        for e in (refs['endpoint']+refs['job']+refs['event'])[:60]:
            key=e['path'],e['owner'] or e['name']
            related=sorted(by_owner[key],key=lambda x:x['line'])
            sid=ctx['repo']+'-S-'+sha(chr(31).join(key))[:12]
            scenarios.append(dict(id=sid,interface_id=ctx['repo']+'-I-'+digest([*key,e['detail']])[:12],entry=e['id'],
                evidence_ids=[e['id']]+[x['id'] for x in related],path=e['path'],symbol=key[1]))
            lines+=['### '+sid+' · '+report.esc(key[1]),'',report.esc(e['detail'])+' · '+e['id'],'']
            for name,types in [('外部交互或数据操作',('query','external')),('调用',('call',)),('异常或转换',('exception',)),('已有机制',('dfx',))]:
                items=[report.esc(x['name'])+' '+x['id'] for x in related if x['kind'] in types][:12]
                if items:lines+=['- '+name+'候选包括 '+'、'.join(items)+'。']
            lines+=['']
        if not scenarios:lines+=['当前范围缺少可确定的入口，需沿调用者补查。','']
        points=refs['decision'][:16]+refs['response'][:16]
        if points:
            lines+=['### 待回读的分支和状态码','','|位置|线索|证据|','|---|---|---|']
            for r in points:lines+=['|'+report.esc(r['path'])+'#'+str(r['line'])+'|'+report.esc(r['name']+' '+r['detail'])+'|'+r['id']+'|']
        run['scenarios']=scenarios
        (out/'design-draft.md').write_text(initial.split('## 8 代码质量')[0]+'\n'+'\n'.join(lines)+'\n',encoding='utf8')
    (out/'inventory.json').write_text(json.dumps(run,ensure_ascii=False,indent=2),encoding='utf8')
    return run
