"""File-level internal dependency graph and local function heuristics. Python 3.9+.
Only reads (relative path, source text) pairs. No dynamic imports or build execution.
"""
import ast
from bisect import bisect_right
from collections import defaultdict, deque
from pathlib import PurePosixPath
import re
import sys

MAX_OUT, MAX_IN = 8, 12
MAX_SPAN, MAX_DECISIONS = 80, 12
JAVA_MASK = re.compile(r'//[^\n\r]*|/\*[\s\S]*?(?:\*/|\Z)|"""[\s\S]*?(?:"""|\Z)|'
                       r'"(?:\\.|[^"\\\r\n])*"|\'(?:\\.|[^\'\\\r\n])*\'')
TOKEN = re.compile(r'[\w$]+|&&|\|\||[^\s]')
ROLES = {
    '入口': ('controller','controllers','resource','resources','route','routes','router','routers','endpoint','endpoints','view','views','api','restcontroller'),
    '业务服务': ('service','services','usecase','usecases'),
    '数据访问': ('repository','repositories','dao','daos','repo','repos','mapper','mappers','persistence'),
    '领域': ('domain','entity','entities'),
}
DISALLOWED = {('入口','数据访问'),('业务服务','入口'),('数据访问','入口'),('数据访问','业务服务'),('领域','入口')}


def _role(path):
    obj = PurePosixPath(path)
    for part in [obj.stem] + list(reversed(obj.parts[:-1])):
        words = re.sub(r'([a-z0-9])([A-Z])',r'\1_\2',part).lower().replace('-','_').split('_')
        tail = words[-2] if len(words)>1 and words[-1]=='impl' else words[-1]
        for name, choices in ROLES.items():
            if tail in choices:
                return name
    return ''


def _issue(kind, path, line, symbol, detail, action, benefit, peers=None):
    return dict(kind=kind,path=path,line=max(line,1),symbol=symbol[:180],detail=detail,
                action=action,benefit=benefit,peers=peers or [])


def _complexity(rows, path, name, line, end, decisions):
    span = end-line+1
    if span < MAX_SPAN and decisions < MAX_DECISIONS:
        return
    rows.append(_issue('complexity',path,line,name,
        f'函数第 {line} 至 {end} 行，跨度 {span} 行，分支与短路逻辑计数 {decisions}。'
        f'提示线为跨度 ≥ {MAX_SPAN} 行或计数 ≥ {MAX_DECISIONS}。跨度含注释和空行，计数仅作复杂度线索。',
        '按输入校验、状态计算或外部写入等职责拆出一段可独立测试的逻辑，保留异常传播和事务边界。',
        '复测主路径、边界输入和失败分支，比较拆分前后的最长函数跨度与分支数，并核对返回值及副作用。'))


def _python(path, text, rows):
    try:
        tree = ast.parse(text)
    except (SyntaxError, RecursionError, ValueError, OverflowError):
        return None
    mod = PurePosixPath(path).with_suffix('').parts
    package = mod[:-1]
    if mod[-1] == '__init__':
        mod = package
    refs = []
    defs = (ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef,ast.Lambda)
    decisions = (ast.If,ast.IfExp,ast.For,ast.AsyncFor,ast.While,ast.ExceptHandler,ast.comprehension)
    # A stack records the closest enclosing function so nested functions do not inflate their parents.
    stack = [(tree, None, '')]
    functions = []
    while stack:
        node, enclosing, scope = stack.pop()
        if isinstance(node, ast.Import):
            for a in node.names:
                refs.append((a.name,node.lineno,False))
        elif isinstance(node,ast.ImportFrom):
            if node.level:
                if node.level > len(package):
                    continue
                base = '.'.join(package[:len(package)-node.level+1])
                if node.module:
                    base += '.'+node.module
            else:
                base = node.module or ''
            for a in node.names:
                refs.append((base+'.'+a.name,node.lineno,True))
        elif isinstance(node,defs):
            enclosing = None
            if not isinstance(node,ast.Lambda):
                scope = (scope+'.'+node.name if scope else node.name)[-160:]
                if not isinstance(node, ast.ClassDef):
                    enclosing = [scope,node.lineno,node.end_lineno or node.lineno,0]
                    functions.append(enclosing)
        elif enclosing is not None:
            if isinstance(node,decisions) or node.__class__.__name__=='match_case':
                enclosing[3] += 1
                if isinstance(node,ast.comprehension):
                    enclosing[3] += len(node.ifs)
            elif isinstance(node,ast.BoolOp):
                enclosing[3] += len(node.values)-1
        # TYPE_CHECKING imports cannot cause runtime initialization cycles.
        if isinstance(node,ast.If) and (getattr(node.test,'id',None)=='TYPE_CHECKING' or
                                        getattr(node.test,'attr',None)=='TYPE_CHECKING'):
            children = node.orelse
        else:
            children = list(ast.iter_child_nodes(node))
        stack.extend((n,enclosing,scope) for n in reversed(children))
    for record in functions:
        _complexity(rows,path,*record)
    definitions = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    anchor = next((node.lineno for node in tree.body if isinstance(node, definitions)), None)
    if anchor is None:
        anchor = next((node.lineno for node in tree.body if not isinstance(node, ast.Expr)), 1)
    return '.'.join(mod),refs,anchor


def _java(path,text,rows):
    clean=JAVA_MASK.sub(lambda m:re.sub(r'[^\n]',' ',m.group()),text)
    lines=[i for i,c in enumerate(clean) if c=='\n']
    def lineno(i):
        return 1+bisect_right(lines,i)
    pkg=re.search(r'\bpackage\s+([\w$.]+)\s*;',clean)
    package=pkg[1] if pkg else ''
    refs={}
    imports=set()
    for m in re.finditer(r'\bimport\s+(static\s+)?([\w$.]+(?:\*)?)\s*;',clean):
        val=m[2].rsplit('.',1)[0] if m[1] else m[2]
        if not val.endswith('*'):
            refs.setdefault(val,lineno(m.start()))
            imports.add(val.rsplit('.',1)[-1])
    # Heuristic for same-package types: only typical type positions, never arbitrary string literals.
    clean=re.sub(r'\b(?:package|import)\s+[^;{}]*;',lambda m:re.sub(r'[^\n]',' ',m.group()),clean)
    # Exclude calls, annotations and control blocks by pairing the parameter parentheses.
    words,positions=[],[]
    for m in TOKEN.finditer(clean):
        positions.append(m.start())
        words.append(m.group())
    parens,braces,opened=[],[],{}
    skip={'if','for','while','catch','switch','try','synchronized','return','throw','new','assert'}
    score=[0]
    for i,t in enumerate(words):
        score.append(score[-1]+int(t in {'if','for','while','catch','case','&&','||'} or
                                   (t=='?' and i>0 and words[i-1] not in {'<',','})))
        if t[0].isupper() and t not in imports:
            prev = words[i-1] if i else ''
            nxt = words[i+1] if i+1<len(words) else ''
            if prev=='.' and i>=2:
                # An explicit fully qualified class reference, e.g. pkg.sub.MyType.
                k=i-2
                while k>=2 and words[k-1]=='.' and words[k-2][0].islower():
                    k-=2
                if words[k][0].islower():
                    refs.setdefault(''.join(words[k:i+1]),lineno(positions[i]))
            elif (prev in {'extends','implements','new','<','instanceof','throws','@'} or
                  nxt in {'.','<','[','('} or (nxt and nxt[0].isalpha())):
                refs.setdefault((package+'.' if package else '')+t,lineno(positions[i]))
        if t=='(':
            parens.append(i)
        elif t==')' and parens:
            opened[i]=parens.pop()
        elif t=='{':
            j=i-1
            if j>=0 and words[j]!=')':
                while j>=0 and words[j] not in {'{','}',';',')','='}:
                    j-=1
                if j<0 or 'throws' not in words[j+1:i]:
                    j=-1
            a=opened.get(j,-1)-1
            if (a>=1 and words[a] not in skip and words[a-1] not in ('.','@','new')
                    and re.fullmatch(r'[\w$]+',words[a])):
                braces.append((a,i))
            else:
                braces.append(None)
        elif t=='}' and braces:
            fn=braces.pop()
            if fn:
                a,opening=fn
                _complexity(rows,path,words[a],lineno(positions[a]),lineno(positions[i]),score[i]-score[opening])
    name=(package+'.' if package else '')+PurePosixPath(path).stem
    # File-level issues and peer links should point at the named type, not its license or annotation.
    declarations = list(re.finditer(r"(?<!\.)\b(?:class|interface|enum|record)\s+([\w$]+)",clean))
    target = next((m for m in declarations if m[1] == PurePosixPath(path).stem), None)
    if target is None:
        target = declarations[0] if declarations else re.search(r"\S", clean)
    anchor = lineno(target.start()) if target else 1
    return name, [(key,val,False) for key,val in refs.items()],anchor


def _components(edges, incoming):
    """Iterative Kosaraju, avoiding the recursion limit for deep graphs."""
    visited,order=set(),[]
    for start in sorted(edges):
        if start in visited:
            continue
        visited.add(start)
        stack=[(start,iter(edges[start]))]
        while stack:
            u,links=stack[-1]
            v=next(links,None)
            if v is None:
                order.append(u)
                stack.pop()
            elif v not in visited:
                visited.add(v)
                stack.append((v,iter(edges[v])))
    visited.clear()
    for start in reversed(order):
        if start in visited:
            continue
        component=set([start])
        stack=[start]
        visited.add(start)
        while stack:
            u=stack.pop()
            for v in incoming[u]:
                if v not in visited:
                    visited.add(v)
                    component.add(v)
                    stack.append(v)
        if len(component)>1:
            yield component


def _cycle(comp, edges):
    """Return one real edge chain per component, including its closing node."""
    start=min(comp)
    pred={start:None}
    queue=deque([start])
    while queue:
        u=queue.popleft()
        for v in edges[u]:
            if v not in comp:
                continue
            if v==start:
                chain=[u]
                while pred[chain[-1]] is not None:
                    chain.append(pred[chain[-1]])
                return chain[::-1]+[start]
            if v not in pred:
                pred[v]=u
                queue.append(v)
    return []


def analyze(sources):
    rows, refs, names, lookup, anchors = [], {}, {}, {}, {}
    for path, text in sources:
        lang=PurePosixPath(path).suffix.lower()
        if lang not in ('.java','.py'):
            continue
        result=(_python if lang=='.py' else _java)(path,text,rows)
        if result is None:
            continue
        name, links, anchors[path]=result
        names[path]=name or PurePosixPath(path).stem
        refs[path]=(lang,links)
        # Python projects often have src/<package> or multiple application roots.
        # Resolve only unambiguous suffixes. A Java type needs its full package name.
        parts=name.split('.')
        for j in range(min(32,len(parts)) if lang=='.py' else 1):
            key=(lang,'.'.join(parts[j:]))
            lookup[key]=path if key not in lookup else None
    edges={p:{} for p in names}
    incoming=defaultdict(dict)
    for path,(lang,links) in refs.items():
        for name,line,fallback in links:
            if lang=='.py' and name.split('.')[0] in getattr(sys,'stdlib_module_names',()):
                continue
            key=(lang,name)
            if fallback and key not in lookup:
                key=(lang,name.rpartition('.')[0])
            target=lookup.get(key)
            if target and target!=path:
                edges[path].setdefault(target,line)
                incoming[target].setdefault(path,line)
    roles={p:_role(p) for p in names}
    def label(path):
        return names[path].split('.')[-1][:80]
    def peer(path,line):
        return dict(path=path,line=line,symbol=label(path))
    for path in sorted(names):
        out=edges[path]
        inc=incoming[path]
        for target,line in out.items():
            if (roles[path],roles[target]) in DISALLOWED:
                rows.append(_issue('layer',path,line,label(path),
                    f'按文件与目录命名推断，{roles[path]}直接引用{roles[target]}的 {label(target)}。需先核对项目分层约定和类型用途。',
                    '确认是否跨越既有业务边界。若属实，将一处调用移交应用服务，或让双方仅依赖窄接口。',
                    '复扫这条跨层引用，核对调用方接口、鉴权、事务及错误码是否保持一致。',[peer(target,anchors[target])]))
        if len(out)>=MAX_OUT:
            rows.append(_issue('fanout',path,min(out.values()),label(path),
                f'扇出 {len(out)} 个不同的工程内文件，提示线为 {MAX_OUT}。扇入 {len(inc)}，不统计外部库。',
                '按业务场景分组直接依赖，优先将仅服务于一条路径的协作逻辑移到独立组件。',
                '比较拆分前后入口的直接依赖数，检查是否引入新的循环，并回放对应业务场景。',
                [peer(v,anchors[v]) for v in sorted(out)[:12]]))
        if len(inc)>=MAX_IN:
            rows.append(_issue('coupling',path,anchors[path],label(path),
                f'扇入 {len(inc)} 个不同的工程内文件，提示线为 {MAX_IN}。公共契约和通用类型可能合理。',
                '先核对调用方是否因不同需求共同修改该文件。仅在职责确实分叉时，将一组变化频繁的行为移到独立接口。',
                '对照使用方清单与后续共同变更记录，检查同类改动波及的调用者是否减少。',
                [peer(v,inc[v]) for v in sorted(inc)[:12]]))
    for group in _components(edges,incoming):
        chain=_cycle(group,edges)
        if not chain:
            continue
        start=chain[0]
        short=' → '.join(label(p) for p in chain[:12])
        if len(chain)>12:
            short+=' → … → '+label(start)
        rows.append(_issue('cycle',start,edges[start][chain[1]],label(start),
            f'{len(group)} 个文件形成强连通分量，静态引用环示例为 {short}。需区分导入依赖、类型引用和运行时调用。',
            '先确认引用是否仍在使用。删除无用导入，或将一条反向依赖收敛到独立契约，再复查剩余环。',
            '复扫同一范围，核对该环是否消失，并用初始化与关键业务用例验证行为。',
            [peer(v,edges[v][w]) for v,w in zip(chain[1:13],chain[2:14])]))
    return rows
