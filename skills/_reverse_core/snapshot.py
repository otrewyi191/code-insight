"""Offline selection of two immutable Git trees or an in-memory worktree/index image.
Never checkout, build, execute a converter or persist blob contents.
"""
import ast
import collections
import difflib
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess

IGNORE=set(""".git .hg .svn .gradle .mypy_cache .tox .pytest_cache __pycache__ .venv venv env
build target dist site-packages vendor node_modules .idea .vscode .agents .claude .cline .codex
.opencode .cursor .cache .next .ruff_cache .skills .terraform third_party generated generated-sources out""".split())
EXT=set(""".java .py .sql .xml .yaml .yml .properties .conf .toml .ini .gradle .kts .proto .cfg .sh .json .service
.ddl .kt .tf .tfvars .ps1 .jsp .html .ts .tsx .js .jsx .vue .svelte .ftl .avsc .graphql .thrift .csv .po .resx .envexample .groovy .hcl .d .logrotate .cnf""".split())- {'.csv'}
SENSITIVE=re.compile(r'(^\.env|^\.npmrc|\.pem$|\.key$|\.p12$|\.jks$|credentials?([._-]|$)|secrets?([._-]|$)|id_rsa|passwords?([._-]|$)|\d{10,}@|[^\s]+@[^\s]+\.)',re.I)
NOISE=re.compile(r'(?:^|/)(?:tests?|__tests__|itTest|fixtures?|src/test|mock|mocks|specs?)/|(?:^|/)(?:test_|spec_).*\.py$|(?:test|tests|spec)\.(?:java|py|js|ts)$',re.I)
def sha(data):
    return hashlib.sha256(data if isinstance(data,bytes) else data.encode()).hexdigest()
def digest(data):
    return sha(json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(',',':')))
def allowed(path):
    p=PurePosixPath(path)
    return bool(path and not p.is_absolute() and '..' not in p.parts and not set(p.parts[:-1])&IGNORE
                and not re.search(r'[\x00-\x1f\\]|(?:^|/)docs/reverse-design/',path)
                and not SENSITIVE.search(path) and not p.name.endswith(('.min.js','.lock','.map'))
                and p.name not in ('package-lock.json','composer.lock') and
                (p.suffix.lower() in EXT or p.name.lower().startswith(('dockerfile','requirements','logrotate','containerfile','cron')) or 'logrotate.d' in p.parts))
def match(path,prefixes):
    return not prefixes or any(path==x or path.startswith(x+'/') for x in prefixes)
def git(root,*args,stdin=b''):
    env={k:v for k,v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1",GIT_ALLOW_PROTOCOL="",GIT_TERMINAL_PROMPT="0",GIT_CONFIG_GLOBAL=os.devnull,GIT_CONFIG_NOSYSTEM="1")
    try:
        return subprocess.run(['git','--no-optional-locks','--no-replace-objects','--no-pager','-c','protocol.allow=never',
            '-c','core.fsmonitor=false','-c','core.hooksPath='+os.devnull,'-C',str(root),*args],env=env,
            input=stdin,capture_output=True,check=True,timeout=90).stdout
    except (OSError,subprocess.SubprocessError):
        return None
def lookup(root,*args):
    return (git(root,*args) or b'').decode('utf8','replace').strip()
def resolve(root,ref):
    if not ref or not re.fullmatch(r'[\w][\w./~^+-]{0,220}',ref):return None
    r=lookup(root,'rev-parse','--verify',ref+'^{commit}')
    return r if re.fullmatch('[a-f0-9]{40,64}',r) else None

def tree(root,rev,stats):
    listing=git(root,'ls-files','--stage','-z','--','.') if rev=='INDEX' else git(root,'ls-tree','-r','-z',rev,'--','.')
    if listing is None: raise ValueError('指定版本目录读取失败，无法可靠比较。')
    result={}
    for row in listing.split(b'\0'):
        if not row:continue
        meta,raw=row.split(b'\t',1)
        try:path=raw.decode()
        except UnicodeDecodeError:stats['非 UTF-8 路径']+=1;continue
        parts=meta.split()
        if not allowed(path) or parts[0] not in (b'100644',b'100755'):
            stats['格式、目录、敏感路径或链接']+=1
            continue
        if rev=='INDEX' and parts[-1]!=b'0':
            stats['未解决冲突']+=1
            continue
        result[path]=(parts[1] if rev=='INDEX' else parts[-1]).decode()
    return result

def blobs(root,ids,limit,stats):
    # Bound the decoded batch by total byte size. Never request a large blob first.
    ids=sorted(set(ids))
    if not ids:return {}
    raw=git(root,'cat-file','--batch-check',stdin=('\n'.join(ids)+'\n').encode())
    if raw is None: raise ValueError('不能读取历史对象。')
    results={}
    def consume(batch):
        stream=git(root,'cat-file','--batch',stdin=('\n'.join(batch)+'\n').encode())
        if stream is None: raise ValueError('历史对象读取失败。')
        pos=0
        for oid in batch:
            end=stream.index(b'\n',pos)
            header=stream[pos:end].split()
            if header[0].decode()!=oid or header[1]!=b'blob':raise ValueError('历史对象不完整。')
            size=int(header[2])
            data=stream[end+1:end+1+size]
            try:
                if b'\0' in data: raise ValueError()
                results[oid]=data.decode('utf-8-sig')
            except ValueError:stats['二进制或非 UTF-8']+=1
            pos=end+size+2
    batch=[];total=0
    for entry in raw.splitlines():
        row=entry.split()
        if len(row)!=3 or row[1]!=b'blob' or int(row[2])>limit:
            stats['超限或缺失 Git 对象']+=1
            continue
        batch.append(row[0].decode())
        total+=int(row[2])
        if len(batch)>=512 or total>=8*1024*1024:
            consume(batch);batch=[];total=0
    if batch:consume(batch)
    return results

def worktree(root,limit,stats,prefixes=None):
    docs={};hashes={};bad=set()
    def error(_):stats['目录不可读']+=1
    for current,dirs,files in os.walk(root,onerror=error):
        folder=Path(current)
        for d in dirs.copy():
            dest=folder/d
            if (d in IGNORE or dest.is_symlink() or (dest/'.git').exists()
                or (dest/'.code-to-design-output').exists() or dest==root/'docs'/'reverse-design'
                or (hasattr(dest,'is_junction') and dest.is_junction())):
                dirs.remove(d);stats['目录、嵌套仓或链接']+=1
        dirs.sort()
        for name in sorted(files):
            f=folder/name
            path=f.relative_to(root).as_posix()
            if not match(path,prefixes) or not allowed(path):
                stats['范围外、敏感或无关文件']+=1
                continue
            try:
                if f.is_symlink() or not f.is_file() or f.stat().st_size>limit or not f.resolve().is_relative_to(root):
                    raise ValueError()
                data=f.read_bytes()
                if b'\0' in data:raise ValueError()
                docs[path]=data.decode('utf-8-sig')
                hashes[path]=sha(data)
            except (ValueError,OSError):
                bad.add(path)
                stats['链接、二进制、超限或不可读']+=1
    return docs,hashes,bad

def normalize(path,text):
    if path.endswith('.py'):
        try:return ast.dump(ast.parse(text))
        except (SyntaxError,ValueError,RecursionError):return text
    if path.endswith(('.java','.kt','.js','.ts','.tsx','.jsx','.sql','.proto')):
        pattern=r'''"""[\s\S]*?"""|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|''' + (r'--[^\r\n]*|' if path.endswith('.sql') else r'//[^\r\n]*|')+r'/\*[\s\S]*?\*/|\w+|\+\+|--|==|!=|=>|[^\s]'
        return tuple(x for x in re.findall(pattern,text) if not x.startswith(('/*','//' if not path.endswith('.sql') else '--')))
    if path.endswith(('.xml','.html')):
        return re.sub(r'>\s+<','><',re.sub(r'<!--[\s\S]*?-->','',text)).strip()
    if path.endswith('.json'):
        try:return json.loads(text)
        except ValueError:pass
    # Whitespace in YAML, shell, and configuration values can be significant.
    return [x for x in text.splitlines() if x.strip() and not x.lstrip().startswith('#')]

def locations(path,source,symbol):
    if not symbol:return None
    result=set()
    if path.endswith('.py'):
        def visit(node,prefix):
            for n in ast.iter_child_nodes(node):
                if isinstance(n,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)):
                    name=(prefix+'.'+n.name).lstrip('.')
                    if name==symbol or name.endswith('.'+symbol):
                        start=min([n.lineno]+[d.lineno for d in n.decorator_list])
                        result.update(range(start,n.end_lineno+1))
                    visit(n,name)
                else:visit(n,prefix)
        try:visit(ast.parse(source),'')
        except (SyntaxError,ValueError,RecursionError):pass
    elif path.endswith('.java'):
        from spans import _java
        for start,end,name in _java(source):
            if name==symbol or name.endswith('.'+symbol) or name.rsplit('.',1)[0]==symbol:
                result.update(range(start,end+1))
        if re.search(r'\b(?:class|enum|interface|record)\s+'+re.escape(symbol)+r'\b',source):
            result.update(range(1,len(source.splitlines())+1))
    return result

def changes(ctx,known,skip):
    old=ctx['before'];new=ctx['after']
    snap=ctx['mode']=='snapshot'
    paths=ctx['paths'];symbol=ctx['symbol']
    missing=set(old)-set(new)-skip
    added=set(new)-set(old)-skip
    renames={}
    if missing and added:
        by_hash=collections.defaultdict(list)
        for p in sorted(missing):by_hash[sha(old[p])].append(p)
        for p in sorted(added):
            matches=by_hash[sha(new[p])]
            if len(matches)==1 and matches[0] in missing:
                renames[p]=matches[0];missing.remove(matches[0])
        # Conservative similarity matching for a small number of unmatched moves.
        if len(missing)*len(added)<=400:
            for p in sorted(added-set(renames)):
                candidates=sorted(((difflib.SequenceMatcher(None,old[q].splitlines(),new[p].splitlines()).ratio(),q)
                    for q in missing if Path(p).suffix==Path(q).suffix and len(old[q])+len(new[p])<200000),reverse=True)
                if candidates and candidates[0][0]>=.70 and (len(candidates)==1 or candidates[0][0]-candidates[1][0]>.1):
                    renames[p]=candidates[0][1];missing.remove(renames[p])
    result=[]
    for p in sorted((set(new)|missing)-skip):
        prev=renames.get(p,p)
        if not (match(p,paths) or match(prev,paths)):continue
        a=old.get(prev,'');b=new.get(p,'')
        if not snap and a==b and prev==p and p in old and p in new:continue
        kind='snapshot' if snap else 'rename' if p in renames else 'delete' if p not in new else 'add' if p not in old else 'modify'
        if kind=='modify' and normalize(p,a)==normalize(p,b):kind='format'
        add=[];drop=[]
        if kind=='snapshot':
            add=list(range(1,len(b.splitlines())+1))
        elif kind!='format':
            for op,i,j,k,l in difflib.SequenceMatcher(None,a.splitlines(),b.splitlines()).get_opcodes():
                if op!='equal':
                    add.extend(range(k+1,l+1));drop.extend(range(i+1,j+1))
        if symbol:
            ls=locations(p,b,symbol);rs=locations(prev,a,symbol)
            add=[n for n in add if n in ls];drop=[n for n in drop if n in rs]
            if not (add or drop):continue
        reason='测试或样例路径' if NOISE.search(p) else '仅格式或注释' if kind=='format' else '仅移动，无内容变化' if kind=='rename' and not (drop or add) else None
        result.append(dict(id=ctx['repo']+'-C-'+digest([prev,p,kind,sha(a),sha(b)])[:12],path=p,old_path=prev,kind=kind,
                      added=add,removed=drop,untracked=kind=='add' and known is not None and p not in known,excluded=reason))
    return result

def collect(args,root,modules,run_id,repo,focus=None):
    stats=collections.Counter();notes=[]
    paths=args.path;mode=args.scope
    needs_git=bool(set(modules)&{'design','dfx','hotspots'}) or any([args.base,args.commit,args.rev,args.range,args.release,args.staged,args.unstaged,args.worktree])
    head=resolve(root,'HEAD') if needs_git else None
    meta=lookup(root,'branch','--show-current') if head else ''
    target=head;base=release=None;dest='WORKTREE';base_mode='无基线'
    incremental=False;history_range=None
    if args.commit:
        target=resolve(root,args.commit);dest=target
        base=resolve(root,target+'^1') if target else None
        incremental=True;base_mode='单次提交第一父版本'
    elif args.range:
        a,sep,b=args.range.partition('..')
        if not sep or not a or not b:raise ValueError('请指定 A..B。')
        base=resolve(root,a);target=resolve(root,b);dest=target
        if base and target:history_range=base+'..'+target
        incremental=True;base_mode='区间左端版本'
    elif args.staged:
        dest='INDEX';base=head;incremental=True;base_mode='HEAD 到暂存区'
    elif args.unstaged:
        base='INDEX' if head else None;incremental=True;base_mode='暂存区到工作区，含未跟踪'
    else:
        if args.rev:target=resolve(root,args.rev);dest=target
        if args.base:
            other=resolve(root,args.base)
            base=(lookup(root,'merge-base',other,target) or None) if other and target else None
            incremental=True;base_mode='目标分支共同祖先'
        elif args.worktree:
            base=head;incremental=True;base_mode='HEAD 到工作区'
        elif not args.rev and mode!='all' and set(modules)&{'design','dfx'} and not focus:
            base=head;base_mode='HEAD 到工作区'
            if not args.worktree and head:
                for ref in ('origin/main','origin/master','main','master'):
                    if ref==meta:continue
                    ref_sha=resolve(root,ref)
                    ancestor=lookup(root,'merge-base',ref_sha,head) if ref_sha else None
                    if ancestor and ancestor!=head:
                        base=ancestor;base_mode='自动推断共同祖先 '+ref
                        notes.append('请核对自动选取的目标分支。');break
    if not dest or (dest=='INDEX' and not head):
        notes.append('指定目标版本或暂存区缺失，仅能检查可见工作区快照。')
        target=None;dest='WORKTREE';base=None
    if args.release:
        release=resolve(root,args.release)
        if not release:notes.append('指定发布版本不可用，升级继承结论待确认。')
    elif 'dfx' in modules and target and (not args.dimensions or 'upgrade' in args.dimensions):
        anchor=base if base not in (None,'INDEX') else target
        tag=lookup(root,'describe','--tags','--abbrev=0','--match','v[0-9]*','--match','release-*',anchor)
        if tag:
            release=resolve(root,tag)
            if release:notes.append('自动选取可达发布标签作继承候选，请核对是否实际发布。')
    if release and args.dimensions==['upgrade'] and not incremental and mode!='all':
        base=release;incremental=True;base_mode='发布版本到目标'
    if mode=='all':base=None;base_mode='显式快照'
    if (incremental or mode=='changes') and not base:notes.append('增量基线不可用，仅做快照检查，不能将全仓归为本次新增。')
    if (args.staged or args.unstaged or args.worktree) and 'hotspots' in modules:
        notes.append('热点统计以已提交历史为准，未提交差异不增加频次。')
    if not head and needs_git:notes.append('未取得本地提交，无归因或历史频次保证。')
    if head and lookup(root,'rev-parse','--is-shallow-repository')=='true':notes.append('浅克隆，可见历史不完整。')
    if history_range is None and (args.base or args.commit) and base and target:history_range=base+'..'+target
    ctx=dict(root=root,run_id=run_id,repo=repo,branch=meta or None,head=head,base=base,base_mode=base_mode,
             target=target,source=dest,release=release,days=args.days,limit=args.limit,top=args.top,
             paths=paths,symbol=args.symbol,history_range=history_range,no_history=args.no_history or bool((args.range or args.commit) and not history_range) or bool(args.base and not base) or bool(args.rev and not target),
             notes=notes,excluded=stats,after={},before={},released={},changes=[],selected=None,hashes={},mode='history')
    if set(modules)=={'hotspots'}:return ctx
    limit=args.max_mib*1024**2
    bad=set();known=None
    cache={}
    def image(rev):
        if rev not in cache:cache[rev]=tree(root,rev,stats)
        return cache[rev]
    prefix=paths if not set(modules)&{'dfx','design','logs'} else None
    if dest=='WORKTREE':
        ctx['after'],ctx['hashes'],bad=worktree(root,limit,stats,prefix)
        if head:
            index=image('INDEX')
            known=set(index)
            unknown=git(root,'ls-files','--others','--exclude-standard','-z','--','.')
            if unknown is not None:
                untracked={p.decode('utf8','replace') for p in unknown.split(b'\0') if p}
                for path in list(ctx['after']):
                    if path not in known and path not in untracked:
                        del ctx['after'][path];del ctx['hashes'][path]
                        stats['Git 忽略文件或冲突']+=1
            else:notes.append('未取得 Git 忽略规则，按目录排除。')
            trunk=image(head)
            ctx['index_hash']=digest(index)
            ctx['state']={'staged_files':sum(index.get(p)!=trunk.get(p) for p in (index.keys()|trunk.keys())),
                          'untracked_files':len(ctx['after'].keys()-known)}

    else:image(dest)
    if base:image(base)
    if 'INDEX' in (base,dest):ctx['index_hash']=digest(image('INDEX'))
    if release and 'dfx' in modules:image(release)
    objects=blobs(root,[oid for ref,d in cache.items() if ref in (dest,base,release) for oid in d.values()],limit,stats)
    def read(rev):
        data={}
        for p,oid in image(rev).items():
            if oid not in objects:bad.add(p)
            else:data[p]=objects[oid]
        return data
    if dest!='WORKTREE':
        ctx['after']=read(dest)
        ctx['hashes']={p:sha(s) for p,s in ctx['after'].items()}
    if base:ctx['before']=read(base)
    if release and 'dfx' in modules:ctx['released']=read(release)
    if base:
        # Normalize only line endings. A dirty checkout must still invalidate the cache.
        for p in ctx['before'].keys() & ctx['after'].keys():
            if ctx['before'][p].replace('\r\n','\n')==ctx['after'][p].replace('\r\n','\n'):
                ctx['before'][p]=ctx['after'][p]
    ctx['mode']='delta' if base else 'snapshot'
    if stats.get('未解决冲突') and base=='INDEX':
        notes.append('暂存区冲突，差异仅供核查。')
    candidates=changes(ctx,known,bad) if set(modules)&{'design','dfx'} else []
    if base and not candidates and not incremental and mode=='auto':
        notes.append('未发现有效差异，检查当前快照。')
        ctx.update(base=None,before={},mode='snapshot',base_mode='无差异，自动快照')
        if set(modules)&{'design','dfx'}:candidates=changes(ctx,known,bad)
    ctx['changes']=candidates
    if ctx['mode']=='delta':
        selected=[x['path'] for x in candidates if not x['excluded'] and x['path'] in ctx['after']] if set(modules)&{'design','dfx'} else [
            p for p,s in ctx['after'].items() if match(p,paths) and ctx['before'].get(p)!=s]
    else:
        selected=[p for p,s in ctx['after'].items() if match(p,paths) and (not args.symbol or locations(p,s,args.symbol))]
    ctx['selected']=sorted(selected)
    if stats.get('未解决冲突'):notes.append('暂存区存在未解决冲突，请核查对应差异。')
    if args.symbol:notes.append('符号按名称及声明范围定位。Java 重载、同一行多方法和动态调用需人工复核。')
    if not selected and not candidates:notes.append('该范围没有匹配的可分析文件。')
    ctx['snapshot']=digest([ctx['hashes'],ctx.get('index_hash')])
    ctx['baseline_hash']=digest({p:sha(s) for p,s in ctx['before'].items()})
    return ctx
