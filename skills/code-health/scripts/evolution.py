"""Bounded Git blob analysis. Do not check out, import or run target code."""
from __future__ import annotations
import ast
from collections import Counter, defaultdict
import difflib
from hashlib import blake2s
import io
from itertools import combinations
from pathlib import PurePosixPath
import re
import subprocess
import time
import tokenize

from history import _git, SHA, _date, _commits
from methods import _java
from clones import _JAVA

BLOB_LIMIT = 1024 * 1024
SYMBOL_CAP = 32
PAIR_LIMIT = 200
ERRORS = (OSError, ValueError, IndexError, subprocess.SubprocessError, OverflowError, RecursionError)
SUFFIXES = ('.java', '.py', '.properties', '.yaml', '.yml', '.toml', '.ini', '.json', '.xml', '.sql', '.proto')
SKIP = [
    ('test', r'(^|/)(tests?|fixtures?|testdata|src/it|integrationtests?)/|(?:^|/)test_[^/]+\.py$|_test\.py$|tests?\.java$'),
    ('generated', r'(^|/)(generated[^/]*|build|target|dist|out|__pycache__)/|(_pb2(?:_grpc)?\.py|\.generated\.java)$'),
    ('vendor', r'(^|/)(vendor|third[_-]?party|external|node_modules|site-packages|\.?venv|\.git|\.agents|\.cline|\.claude|\.codex|\.opencode|docs/reverse-design)/'),
    ('sensitive', r'(^|/)(secrets?|passwords?|credentials?)([./_-]|$)|@|://'),
]
SKIP = [(k, re.compile(exp, re.I)) for k, exp in SKIP]
BRANCH = {'if', 'elif', 'for', 'while', 'case', 'catch', 'except', '?', '&&', '||', 'and', 'or'}
ROUTE = re.compile(r'@\s*(?:\w+\.)*(?:\w*Mapping|Scheduled|KafkaListener|RabbitListener|route|get|post|put|delete|patch|router|task)\b|\brpc\s+\w+', re.I)


def skip(path):
    if not path.lower().endswith(SUFFIXES):
        return 'unrelated'
    if (PurePosixPath(path).is_absolute() or '..' in PurePosixPath(path).parts or
            any(ord(c)<32 for c in path) or "\\" in path):
        return 'unsupported_path'
    return next((k for k, pat in SKIP if pat.search(path)), '')


def in_scope(path, prefixes):
    return not prefixes or any(path == p.rstrip('/') or path.startswith(p.rstrip('/')+'/') or
                               p in ('', '.') for p in prefixes)


def matches(name, wanted):
    return not wanted or name == wanted or name.endswith('.'+wanted) or name.startswith(wanted+'.') or wanted.endswith('.'+name)


def _resolve(root, name):
    if not name or name.startswith('-') or ':' in name or '..' in name or any(ord(c)<32 for c in name):
        raise ValueError('invalid commit')
    ref = _git(root, 'rev-parse', '--verify', name+'^{commit}').strip()
    if not SHA.fullmatch(ref):
        raise ValueError('unknown commit')
    return ref.decode()


def _raw(root, ids):
    """Raw diff-tree output references blob IDs, never executes clean/smudge drivers."""
    if not ids:
        return {}
    raw = _git(root, 'diff-tree','--stdin','-r','--raw','--no-abbrev','-z',
               '--no-ext-diff','--no-textconv','--no-relative','--find-renames=50%',
               '-l500','--ignore-submodules=all','--no-color',payload=b'\n'.join(ids)+b'\n')
    parts = raw.split(b'\0')
    found = {}
    i = 0
    while i < len(parts)-1:
        sha = parts[i]
        i += 1
        if sha not in ids:
            raise ValueError('unrecognized commit')
        rows = []
        while parts[i].startswith(b':'):
            m0, m1, b0, b1, code = parts[i][1:].split()
            old = new = parts[i+1]
            i += 2
            if code[:1] in (b'R',b'C'):
                new = parts[i]
                i += 1
            ok = all(m in {b'100644',b'100755',b'000000'} for m in (m0,m1))
            rows.append((code[:1].decode(),old,new,b0,b1,ok))
        found[sha] = rows
    return found


def _load(root, ids):
    """Bound per-batch memory. Files above 1 MiB are counted as skipped."""
    ids = list(dict.fromkeys(i for i in ids if i.strip(b'0')))
    if not ids:
        return {}
    sizes = _git(root,'cat-file','--batch-check',payload=b'\n'.join(ids)+b'\n')
    allowed = {}
    for line in sizes.splitlines():
        fields = line.split()
        if len(fields)==3 and fields[1]==b'blob' and int(fields[2]) <= BLOB_LIMIT:
            allowed[fields[0]] = int(fields[2])
    data = {}
    while allowed:
        group, n = [], 0
        while allowed and n < 8*BLOB_LIMIT:
            oid, size = allowed.popitem()
            group.append(oid)
            n += size
        blob = _git(root,'cat-file','--batch',payload=b'\n'.join(group)+b'\n')
        pos = 0
        for oid in group:
            end = blob.index(b'\n',pos)
            obj, typ, size = blob[pos:end].split()
            if obj!=oid or typ!=b'blob':
                raise ValueError('missing blob')
            pos = end+1
            block = blob[pos:pos+int(size)]
            pos += int(size)+1
            if b'\0' in block:
                continue
            try:
                data[oid] = block.decode('utf-8-sig')
            except UnicodeError:
                continue
    return data


def _py_spans(tree):
    stack = [(tree,'')]
    while stack:
        node, prefix = stack.pop()
        if isinstance(node,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)):
            name = prefix+node.name
            first = min([node.lineno]+[d.lineno for d in node.decorator_list])
            yield first, node.end_lineno or node.lineno, name, isinstance(node,ast.ClassDef)
            prefix = name+'.'
        stack.extend((child,prefix) for child in ast.iter_child_nodes(node))


def _normalized(path, text):
    """Comparable symbols and per-line tokens; no source is persisted."""
    lines = text.splitlines()
    py, java = path.endswith('.py'), path.endswith('.java')
    spans, ts, signature = [], defaultdict(list), None
    parser = 'config'
    try:
        if py:
            parser = 'ast'
            tree = ast.parse(text)
            signature = ast.dump(tree,include_attributes=False)
            spans = list(_py_spans(tree))
            for token in tokenize.generate_tokens(io.StringIO(text).readline):
                if token.type in (tokenize.NAME,tokenize.NUMBER,tokenize.STRING,tokenize.OP):
                    ts[token.start[0]].append(token.string)
        elif java:
            parser = 'lexical'
            spans = [(u,v,f,False) for u,v,f in _java(text)]
            line, pos = 1,0
            for m in _JAVA.finditer(text):
                line += text.count('\n',pos,m.start())
                pos = m.start()
                if not m[0].startswith(('//','/*')):
                    ts[line].append(m[0])
            signature = tuple(t for toks in ts.values() for t in toks)
            depth, types, pending = 0, [], None
            for number,tokens in ts.items():
                for j,t in enumerate(tokens):
                    if t in ('class','interface','record','enum') and j+1 < len(tokens) and tokens[j+1].isidentifier():
                        pending = (number, tokens[j+1])
                    if t=='{':
                        depth += 1
                        if pending:
                            types.append((depth,*pending))
                            pending = None
                    if t=='}':
                        if types and types[-1][0]==depth:
                            d, first, name = types.pop()
                            spans.append((first,number,name,True))
                        depth -= 1
            if depth:
                raise ValueError('unbalanced')
    except (SyntaxError,RecursionError,OverflowError,ValueError,tokenize.TokenError):
        parser, spans, signature = 'fallback', [], None
        ts.clear()
    if parser in ('config','fallback'):
        comment = ('#','!') if path.endswith(('.properties','.yaml','.yml','.ini','.toml')) else ('--',) if path.endswith('.sql') else ()
        for number, row in enumerate(lines,1):
            # YAML indentation may be meaningful. Preserve it for comparison.
            if row.strip() and not row.lstrip().startswith(comment):
                ts[number] = [row.rstrip()]
        signature = tuple(tuple(t) for t in ts.values())
    counts = Counter((name,cl) for _,_,name,cl in spans)
    owners, classes = {}, {}
    for first,last,name,cl in sorted(spans,key=lambda r:r[1]-r[0],reverse=True):
        dst = classes if cl else owners
        for line in range(first,last+1):
            dst[line] = name if counts[(name,cl)]==1 and (not java or line not in dst) else ''
    tokens = [tuple(t) for t in ts.values()]
    windows = Counter(tuple(tokens[i:i+4]) for i in range(len(tokens)-3) if sum(map(len,tokens[i:i+4])) >= 16)
    metrics = dict(lines=len(lines), methods=sum(not cl for _,_,_,cl in spans),
                   classes=sum(cl for _,_,_,cl in spans),
                   branches=sum(t in BRANCH for toks in tokens for t in toks),
                   imports=sum(toks[0] in ('from','import') for toks in tokens),
                   duplicates=sum(n-1 for n in windows.values()))
    return dict(signature=signature, parser=parser, metrics=metrics, ts=ts, owners=owners, classes=classes,
                types=set(classes.values())-{''}, functions=set(owners.values())-{''},
                routes={i for i,row in enumerate(lines,1) if i in ts and ROUTE.search(row)},
                keys={m[1] for r in lines if (m:=re.match(r'^\s*["\']?([\w.-]+)["\']?\s*[:=]',r))}
                     if parser=='config' else set())


def _delta(path,old,new,wanted,new_file,deleted):
    """Use old and new line evidence. A replaced method may contribute to both rankings."""
    a,b = _normalized(path,old),_normalized(path,new)
    if a['signature']==b['signature'] and a['parser']==b['parser']:
        return 'format',None
    old_lines,new_lines = list(a['ts']),list(b['ts'])
    one,two = [[tuple(line) for line in snap['ts'].values()] for snap in (a,b)]
    matcher = difflib.SequenceMatcher(None,one,two,autojunk=max(len(one),len(two))>500)
    removed,added = [],[]
    for op,u,v,w,x in matcher.get_opcodes():
        if op!='equal':
            removed.extend(old_lines[u:v])
            added.extend(new_lines[w:x])
    # A Python indentation-only semantic change is visible in the AST.
    if not removed and not added and a['parser']==b['parser']=='ast':
        for i,(x,y) in enumerate(zip(old.splitlines(),new.splitlines()),1):
            if x!=y and i in a['ts'] and i in b['ts']:
                removed.append(i)
                added.append(i)
    if wanted:
        def keep(s,lines):
            return [i for i in lines if any(z and matches(z,wanted) for z in
                    (s['owners'].get(i),s['classes'].get(i)))]
        removed,added = keep(a,removed),keep(b,added)
    if not removed and not added:
        return 'symbol_miss' if wanted else 'unlocated',None
    def by(s,lines,key):
        return {s[key][i] for i in lines if s[key].get(i)}
    fm,fp = by(a,removed,'owners'),by(b,added,'owners')
    cm,cp = by(a,removed,'classes'),by(b,added,'classes')
    gained = fp-a['functions']
    reasons = []
    if new_file:
        reasons.append('新增文件')
    if cp-a['types']:
        reasons.append('新增类型')
    if gained:
        reasons.append('新增方法')
    if (b['routes'] & set(added)) and len(b['routes'])>len(a['routes']):
        reasons.append('新增入口声明')
    if b['keys']-a['keys']:
        reasons.append('新增配置键')
    def branches(s,nums,fn):
        return sum(t in BRANCH for i in nums if s['owners'].get(i)==fn for t in s['ts'][i])
    extended = [fn for fn in sorted(fp-gained) if branches(b,added,fn)>branches(a,removed,fn)]
    if extended:
        reasons.append('既有方法增加分支')
    if not reasons and added and not removed:
        reasons.append('存量内插入')
    def locations(s,nums):
        d = {}
        for i in nums:
            name = s['owners'].get(i) or s['classes'].get(i) or ''
            d.setdefault(name,i)
        return [dict(line=i,symbol=name) for name,i in d.items()]
    growth_lines=[]
    if reasons:
        growth_lines=[i for i in added if b['owners'].get(i) in gained or
                      (b['owners'].get(i) in extended and any(t in BRANCH for t in b['ts'][i]))]
        if not growth_lines:
            growth_lines=[i for i in added if i in b['routes'] or b['classes'].get(i) in cp-a['types']] or added
    return '',dict(growth=reasons,edit='删除文件' if deleted else
                    '删除或替换既有逻辑' if removed else '',methods=sorted(fm|fp),classes=sorted(cm|cp),
                    new_methods=sorted(gained),extended_methods=extended,removed_methods=sorted(fm-b['functions']),
                    old_locations=locations(a,removed),locations=locations(b,added),growth_locations=locations(b,growth_lines),
                    adds=len(added),deletes=len(removed),before=a['metrics'],after=b['metrics'],
                    parser='fallback' if 'fallback' in (a['parser'],b['parser']) else b['parser'],
                    fingerprint=tuple(tuple(s['ts'][i]) for s,nums in ((a,removed),(b,added)) for i in nums))


def _key(repo,*fields):
    return str(repo)+'-H-'+blake2s(str(fields).encode(),digest_size=8).hexdigest()


def _collect(ctx,d):
    root = ctx['root']
    interval = ctx.get('history_range')
    head = ctx.get('target') or 'HEAD'
    if interval:
        left,sep,right = interval.partition('..')
        if not sep or right.startswith('.') or not left or not right:
            raise ValueError('expected A..B')
        base,head = _resolve(root,left),_resolve(root,right)
        rev = base+'..'+head
        d['range'] = rev
    else:
        head = _resolve(root,head)
        rev = head
    d['head'] = head
    d['shallow'] = _git(root,'rev-parse','--is-shallow-repository').strip()==b'true'
    prefix = _git(root,'rev-parse','--show-prefix').rstrip(b'\r\n')
    end = int(time.time())
    start = 0 if interval else max(0,(end//86400+1-d['days'])*86400)
    d.update(window_start=None if interval else _date(start),window_end=_date(end))
    history,d['truncated'],fallback = _commits(root,rev,start,end,d['limit'],details=True)
    d['status'] = 'ok'
    if history:
        d['actual_start'],d['actual_end'] = [_date(f(r[2] for r in history)) for f in (min,max)]
    for value,msg in ((fallback,'旧版 Git 采用兼容时间筛选，可能漏计时间错序的记录。'),
                      (d['shallow'],'浅克隆仅统计可见样本，浅边界排除。'),
                      (d['truncated'],'可达提交数超过上限，统计只覆盖已取样部分。')):
        if value:
            d['status']='partial'
            d['notes'].append(msg)
    excluded = d['excluded']
    queue, wanted = {}, {item[0] for item in history}
    def path_of(p):
        return p[len(prefix):].decode('utf8','replace') if p.startswith(prefix) else None
    for k in range(0,len(history),24):
        batch = history[k:k+24]
        raw = _raw(root,[r[0] for r in batch if len(r[1])==1])
        for oid,parents,stamp,feat,fix,revflag,req,mr in batch:
            d['inspected'] += 1
            lineage = queue.pop(oid,{})
            if len(parents)!=1:
                excluded['merges' if parents else 'roots'] += 1
                for parent in parents:
                    if parent in wanted:
                        queue.setdefault(parent,lineage.copy())
                continue
            records = raw.get(oid,[])
            created = sum(r[0]=='A' for r in records)
            bulk = len(records)>=30 or (created>=10 and created*5>=len(records)*4)
            entries,updates = [],{}
            for code,old,new,b0,b1,regular in records:
                op,np = path_of(old),path_of(new)
                path = lineage.get(new,np if np and in_scope(np,ctx.get('paths')) else None)
                if code=='R':
                    excluded['renames_seen'] += 1
                    updates[new]=None
                    updates[old]=path
                elif code=='A' and new in lineage:
                    updates[new]=None
                if bulk:
                    continue
                if not path or not (op or np):
                    excluded['outside']+=1
                    continue
                # A file selection follows its renamed predecessor inside this project.
                # A directory selection never reads a predecessor from another directory.
                if (ctx.get('paths') and path not in ctx['paths'] and
                        any(q and not in_scope(q,ctx['paths']) for q in (op,np))):
                    excluded['boundary_move']+=1
                    continue
                reason = skip(path) or skip(op or path) or skip(np or path)
                if reason:
                    excluded[reason]+=1
                    continue
                if not regular or code not in ('M','A','D','R'):
                    excluded['non_regular']+=1
                    continue
                if code=='R' and (not op or not np):
                    excluded['boundary_move']+=1
                    continue
                if b0==b1:
                    excluded['pure_move' if code=='R' else 'metadata']+=1
                    continue
                entries.append((code,path,op,np,b0,b1))
            lineage.update(updates)
            parent = parents[0]
            if parent in wanted:
                if parent in queue:
                    for old,path in lineage.items():
                        if path or old not in queue[parent]:
                            queue[parent][old]=path
                else:
                    queue[parent]=lineage
            if bulk:
                excluded['bulk']+=1
                continue
            blobs = _load(root,[x for row in entries for x in row[-2:]])
            items, edits = [],Counter()
            for code,path,op,np,b0,b1 in entries:
                if (b0.strip(b'0') and b0 not in blobs) or (b1.strip(b'0') and b1 not in blobs):
                    excluded['binary_size_or_encoding']+=1
                    continue
                old,new = blobs.get(b0,''),blobs.get(b1,'')
                if re.search(r'(?im)(?:@generated\b|auto[- ]generated|generated by .*do not edit)',(old[:500]+new[:500])):
                    excluded['generated']+=1
                    continue
                reason,record = _delta(path,old,new,ctx.get('symbol'),code=='A',code=='D')
                if reason:
                    excluded[reason]+=1
                    continue
                if (not record['growth'] and feat and record['adds']>record['deletes'] and
                        code not in ('A','D')):
                    record['growth'].append('扩展标题且存量有效行净增')
                    record['growth_locations']=record['locations']
                edits[record.pop('fingerprint')] += 1
                sha = oid.decode()
                record.update(path=path,old_path=op,new_path=np,commit=sha,parent=parent.decode(),
                              date=_date(stamp),change=code,feature_title=feat,fix_title=fix,
                              revert_title=revflag,has_ticket=bool(req),mr_title=mr,
                              id=_key(ctx['repo'],sha,path,op))
                items.append(record)
            if len(items)>=5 and max(edits.values())*5>=4*len(items):
                excluded['mechanical'] += 1
                continue
            if not items:
                excluded['no_event']+=1
                continue
            yield items,req


def _stats(events):
    days = {e['date'][:10] for e in events}
    return dict(count=len(events),days=len(days),frequent=len(days)>=2 and len(events)>=3,
                evidence_ids=[e['id'] for e in events[:5]])


def _aggregate(ctx,d):
    by_path = defaultdict(list)
    groups = {kind:defaultdict(list) for kind in ['file','class','method']}
    pair_counts = {kind:Counter() for kind in groups}
    directories, breadth = defaultdict(set),Counter()
    for e in d['evidence']:
        by_path[e['path']].append(e)
        breadth[e['commit']]+=1
        if e['change']=='A':
            directories[str(PurePosixPath(e['path']).parent)].add(e['path'])
    d['new_directories'] = sorted([dict(path=k,new_files=len(v)) for k,v in directories.items()],
                                  key=lambda x:(-x['new_files'],x['path']))[:d['top']]
    d['files']=[]
    for path,events in by_path.items():
        extended=[x for x in events if x['growth']]
        edited=[x for x in events if x['edit']]
        first,last=events[-1],events[0]
        d['files'].append(dict(path=path,growth=_stats(extended),edits=_stats(edited),
              new_files=sum(e['change']=='A' for e in events),touches=len(events),
              overlap=sum(bool(e['growth'] and e['edit']) for e in events),
              added_branches=sum(bool(e['extended_methods']) for e in events),
              fixes=sum(e['fix_title'] for e in events),reverts=sum(e['revert_title'] for e in events),
              title_hints=sum(e['feature_title'] for e in events),evidence_ids=[e['id'] for e in events[:5]],
              samples=[e['commit'] for e in events[:5]],deleted=last['change']=='D',
              trend=dict(start=first['parent'],end=last['commit'],before=first['before'],after=last['after'],
                         comparable=all(e['parser']!='fallback' for e in events),
                         breadth=[breadth[first['commit']],breadth[last['commit']]])))
    for key in ['growth','edits']:
        d[key]=[x for x in sorted(d['files'],key=lambda x:(-x[key]['count'],-x[key]['days'],-x['touches'],x['path']))
                if x[key]['count']][:d['top']]
    rows = d['growth']+d['edits']
    d['paths']=list(dict.fromkeys(x['path'] for x in rows if not x['deleted']))
    d['paths_overlap']=sorted(set(r['path'] for r in d['growth'])&set(r['path'] for r in d['edits']))
    for kind,by_key in groups.items():
        by_commit=defaultdict(set)
        for e in d['evidence']:
            keys = [e['path']] if kind=='file' else [e['path']+'::'+f for f in e['classes' if kind=='class' else 'methods']]
            for k in keys:
                by_key[k].append(e)
            by_commit[e['commit']].update(keys)
        for keys in by_commit.values():
            if len(keys)>SYMBOL_CAP:
                d['excluded']['wide_'+kind+'_pairs']+=1
                continue
            pair_counts[kind].update(combinations(sorted(keys),2))
        d[kind+'s' if kind=='method' else 'classes' if kind=='class' else 'file_counts']=[
            dict(key=k,hits=len(items),evidence_ids=[x['id'] for x in items[:5]])
            for k,items in sorted(by_key.items(),key=lambda row:(-len(row[1]),row[0]))]
        pairs = sorted(((n,a,b) for (a,b),n in pair_counts[kind].items() if n>=2),
                       key=lambda p:(-p[0],p[1],p[2]))
        for n,a,b in pairs[:PAIR_LIMIT]:
            def valid(key):
                return [e['commit'] for e in by_key[key] if len(by_commit[e['commit']])<=SYMBOL_CAP]
            x,y = valid(a),valid(b)
            y_set=set(y)
            sha=[s for s in x if s in y_set]
            d['pairs'].append(dict(kind=kind,a=a,b=b,together=n,n_a=len(x),n_b=len(y),
                 b_given_a=round(n/len(x),4),a_given_b=round(n/len(y),4),
                 jaccard=round(n/(len(x)+len(y)-n),4),commits=sha[:5]))
        if len(pairs)>PAIR_LIMIT:
            d['excluded']['cropped_'+kind+'_pairs']=len(pairs)-PAIR_LIMIT
    d.pop('file_counts',None)
    d['mean_files_per_commit']=round(sum(breadth.values())/len(breadth),3) if breadth else None
    parse_degraded = sum(e['parser']=='fallback' for e in d['evidence'])
    if parse_degraded:
        d['notes'].append(f'{parse_degraded} 项文件差异降级为文本，未用于方法定位。')
        d['status']='partial'
    if d['excluded']['binary_size_or_encoding']:
        d['notes'].append('部分历史对象过大、非 UTF-8、缺失或为二进制。')
        d['status']='partial'
    if not d['commits']:
        d['notes'].append('未取得有效历史样本，热点不可判定。')


def analyze(ctx):
    d=dict(status='unavailable',days=min(36500,max(1,ctx.get('days',180))),limit=min(100000,max(1,ctx.get('limit',1500))),
           top=max(1,ctx.get('top',15)),inspected=0,commits=0,notes=[],excluded=Counter(),
           evidence=[],pairs=[],shallow=False,truncated=False,range=None)
    req_files=defaultdict(set)
    if ctx.get('no_history'):
        d['notes'].append('调用方关闭历史分析。')
    else:
        try:
            for items,req in _collect(ctx,d):
                d['evidence']+=items
                d['commits']+=1
                if len(req)==1:
                    req_files[req[0]].update(i['path'] for i in items)
        except ERRORS as ex:
            d['status']='partial' if d['commits'] else 'unavailable'
            d['notes'].append('Git 历史或指定区间不可完整读取，保留已完成的提交。错误类型 '+type(ex).__name__)
    d['ticket_signals']=len(req_files)
    d['mean_files_per_ticket_signal']=round(sum(map(len,req_files.values()))/len(req_files),3) if req_files else None
    _aggregate(ctx,d)
    return d
