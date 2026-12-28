"""Public API for the three independently schedulable analyses."""
import ast
from collections import Counter
from hashlib import blake2s
import json
import re
from pathlib import Path

import evolution


def _esc(value):
    return (str(value).replace('&','&amp;').replace('<','&lt;').replace('>','&gt;')
            .replace('`','&#96;').replace('[','&#91;').replace('|','&#124;').replace('\r',' ').replace('\n',' '))


def _table(lines,heading,columns,rows):
    lines.extend(['## '+heading,''])
    if not rows:
        lines.extend(['本范围内无可报告的样本。',''])
        return
    for row in [columns,['---']*len(columns)]+rows:
        lines.append('| '+' | '.join(map(_esc,row))+' |')
    lines.append('')


def _write(ctx,out,d,json_name,md_name,lines):
    d.update({key:ctx.get(key) for key in ('run_id','repo','base','target')})
    d['version']='2.0'
    out.mkdir(parents=True,exist_ok=True)
    if any((out/name).exists() or (out/name).is_symlink() for name in (json_name+'.json',md_name+'.md')):
        raise FileExistsError('请指定新目录，保留已有质量报告')
    for path,text in [(json_name+'.json',json.dumps(d,ensure_ascii=False,indent=2)),(md_name+'.md','\n'.join(lines))]:
        with (out/path).open('x',encoding='utf8') as f:
            f.write(text+'\n')
    return d


def _ref(repo,kind,*parts):
    return repo+'-'+kind+'-'+blake2s(str(parts).encode(),digest_size=7).hexdigest()


def hotspots(ctx,out):
    d=evolution.analyze(ctx)
    top=d['top']
    evidence={r['id']:r for r in d['evidence']}
    window=d['range'] or f"含当天的最近 {d['days']} 个 UTC 自然日"
    L=['# 热点分析 · 扩展与存量修改','',
       f"历史状态 {d['status']}。取样范围 {_esc(window)}，终点 {_esc(d.get('head','不可用'))}。上限 {d['limit']} 条，检查 {d['inspected']} 条，有效 {d['commits']} 条。浅克隆 {d['shallow']}，截断 {d['truncated']}。",
       '',f"实际已读提交时间（UTC）{d.get('actual_start','未知')} 至 {d.get('actual_end','未知')}。平均每个有效提交影响 {d['mean_files_per_commit'] if d['commits'] else '未知'} 个纳入范围的文件。",'']
    if d['ticket_signals']:
        L += [f"标题中含单个需求编号的分组有 {d['ticket_signals']} 个，每组平均影响 {d['mean_files_per_ticket_signal']} 个不同文件。编号仅为线索，需核对需求台账。",'']
    for note in d['notes']:
        L += ['- '+note]
    L += ['','每榜按文件和提交去重。扩展依据新增类型、方法、入口、分支、配置键或纯插入等，存量编辑依据旧侧的删除或替换。两项可重合。标题只作辅助线索。每类至少 3 次、跨 2 个 UTC 日记为高频。','',
          '每行可按样本提交和行号回读。旧行对应父版本，新行对应样本提交。完整事件和双侧位置见 [历史证据](hotspots.json)。','']
    def label(e):
        return '、'.join(e['growth']) if e['growth'] else e['edit']
    def loc(r,k):
        where=(r['growth_locations'] if k=='growth' else r['old_locations'])
        sample=where[0] if where else {}
        return r['commit'][:10]+' '+(r['new_path'] if k=='growth' else r['old_path'])+' '+str(sample.get('line','?'))+' '+sample.get('symbol','')
    for k,title in [('growth','新增需求 · 扩展信号'),('edits','存量修改 · 删除及调整')]:
        rows=[]
        for row in d[k]:
            obj=row[k]
            events=[evidence[v] for v in obj['evidence_ids']]
            facts='、'.join(dict.fromkeys(label(e) if k=='growth' else e['edit'] for e in events))
            rows.append([row['path'],obj['count'],obj['days'],'是' if obj['frequent'] else '否',row['new_files'],
                         row['overlap'],row['fixes'],row['reverts'],facts,loc(events[0],k)])
        _table(L,title,['文件','该类提交','活跃天','高频','新建','两类同提交','修复线索','回退线索','近样本原因','样本位置'],rows)
    L+=['两榜重叠文件为 '+('、'.join(map(_esc,d['paths_overlap'])) or '无')+'。修复和回退线索统计该文件全部有效提交，不能据此判定缺陷。','']
    _table(L,'新文件集中目录',['目录','新建的不同文件数'],[[r['path'],r['new_files']] for r in d['new_directories']])
    for key,heading in [('classes','类'),('methods','方法')]:
        _table(L,heading+'实际触达',['历史对象','命中提交','样本提交'],
               [[r['key'],r['hits'],', '.join(evidence[i]['commit'][:10] for i in r['evidence_ids'])] for r in d[key][:top]])
    for kind,name in [('file','文件'),('class','类'),('method','方法')]:
        _table(L,name+'联动',['A','B','同改','A 命中','B 命中','有 A 时也有 B','有 B 时也有 A','典型提交'],
               [[x['a'],x['b'],x['together'],x['n_a'],x['n_b'],f"{x['b_given_a']:.1%}",f"{x['a_given_b']:.1%}",
                ', '.join(c[:10] for c in x['commits'][:3])] for x in d['pairs'] if x['kind']==kind][:top])
    L+=['至少同改 2 次才展示。A 的条件比例分母为 A 触达的有效提交数。单个提交涉及同类对象超过 32 个时不纳入该层联动分子与分母。契约与实现同步演进可能合理，需核实业务边界和变更原因。','']
    trends=[]
    by_path={r['path']:r for r in d['files']}
    for path in d['paths']:
        r=by_path[path]
        t=r['trend']
        trends.append([path,t['start'][:8]+' → '+t['end'][:8]]+
                      [str(t['before'][k])+' → '+str(t['after'][k]) if t['comparable'] or k=='lines' else '降级'
                       for k in ('lines','methods','branches','imports','duplicates')]+[' → '.join(map(str,t['breadth']))])
    _table(L,'榜单对象变化趋势',['文件','父版至末次','行数','方法','分支','导入','重复段','单次涉及文件'],trends)
    L+=['比较已纳入历史中拓扑最早事件的父版本与最近一次事件。行数含注释。方法按声明，分支按条件、循环、异常、短路等关键符号，依赖按导入行。重复段为同文件连续四个有效行且不少于 16 个词法单元的相同片段超出首次的次数。单次涉及文件为这两个事件所属提交在范围内的文件数。配置文件只解释物理行数。跨分支或重写历史需要复核。','',
        '## 数据质量','',
        '以提交人时间为准。排除无父记录、合并、整批至少 30 个文件，或新增至少 10 个且占比达到 80% 的提交。至少 5 个文件且同一差异占八成按机械修改排除。测试、生成、三方及非支持文本排除。只在本地读取对象，未提交内容不参与排名。','',
        'Python 用 AST 与词法分析，Java 用词法近似。Git 按 50% 相似度连接改名，纯移动和可识别的格式调整不计触达。重载、同一行多个声明、内容大幅改写、复杂合并、动态分派、只改注释或配置格式都可能影响归属。方法次数只取命中行，含新增和删除，无法定位的不分摊。','',
        '排除及附加统计如下。roots、merges、bulk、mechanical、no_event 按提交计，其余以文件差异或联动对象对计。renames_seen 为观察数，no_event 与文件类计数可重叠。','',
        _esc(json.dumps(d['excluded'],ensure_ascii=False,sort_keys=True))]
    return _write(ctx,out,d,'hotspots','hotspots',L)


LABELS={'duplicate':'冗余实现','naming':'业务命名','semantics':'业务语义','coupling':'公共依赖',
        'cycle':'循环引用','layer':'跨层依赖','fanout':'依赖面','complexity':'局部复杂度',
        'state':'共享状态','adapter':'委托层','scale':'职责规模','mixed':'业务与设施混杂','nesting':'分支嵌套'}
REVIEW={
    'duplicate': ('相同规则可能需要在多个入口同步修改，遗漏时出现分支差异。','核对是否为互相隔离的校验边界、不同例外或未来独立演进。'),
    'cycle':('引用闭环可能让初始化顺序和接口变化互相影响。','类型引用、编译期约束或保留的无用导入可能没有运行期影响。'),
    'layer':('上层绕开已有服务时可能分别维护事务和业务约束。','确认分层规范，简单查询或只引用契约类型可能合理。'),
    'fanout':('入口直接协调多项能力，依赖变化可能牵动同一流程。','按职责协调多个依赖的编排器不一定需要拆分。'),
    'coupling':('公共文件变动可能触发多处调用方适配。','稳定的公共类型和协议可能本就应被大量引用。'),
    'complexity':('同一方法累计多条规则，增加边界组合的核对成本。','生成代码、显式映射及稳定兼容分支可保留。'),
    'naming':('调用方可能需要回读实现才能确定动作或计量单位。','协议名称、框架回调和约定俗成的词汇应谨慎处理。'),
    'semantics':('调用方可能混淆开关顺序、状态含义或阈值单位。','同值不代表同义，独立开关若已有清晰具名调用可保留。'),
    'state':('多个调用共享同一对象时，修改顺序可能改变后续结果。','不可变封装、启动期只写一次或显式同步需要单独确认。'),
    'adapter':('每次改签名可能连带修改透传层。','稳定的兼容入口、事务、鉴权、埋点和注入边界有独立价值。'),
    'scale':('同一类聚集较多行为，多个需求可能竞争同一文件。','自动生成类型或行为单一的数据映射无需机械拆类。'),
    'mixed':('存储或通信实现变化可能需要修改业务规则。','简单应用服务或集成适配器可以同时持有这两类职责。'),
    'nesting':('内层分支同时依赖多重外部条件，边界遗漏更难被发现。','按协议逐层解包、资源释放和顺序依赖可能要求原有层级。')
}


def _extra(path,text,skipped):
    import coupling
    def row(kind,line,name,detail,action,benefit):
        return dict(kind=kind,path=path,line=line,symbol=name,detail=detail,action=action,benefit=benefit)
    def shared(line,name):
        return row('state',line,name,'出现共享容器或静态可变字段。','核对所有写入点，把依赖调用上下文的写入收窄到局部对象。','比较共享写入点及跨请求残留，保持缓存刷新契约。')
    def large(line,name,n):
        return row('scale',line,name,f'同一类声明了 {n} 个方法或构造器。','只移出一个独立变化的规则，保留对外接口。','对照该规则的责任归属和原调用路径。')
    if path.endswith('.py'):
        try:
            tree=ast.parse(text)
        except (SyntaxError,RecursionError,ValueError,OverflowError):
            skipped.append(dict(path=path,reason='Python AST 不可用'))
            return
        for node in ast.walk(tree):
            if isinstance(node,ast.Compare):
                name=getattr(node.left,'id',None) or getattr(node.left,'attr','')
                if re.search(r'(?:status|state|phase|stage)$',name,re.I) and any(
                        isinstance(o,ast.Constant) and type(o.value) is int for o in node.comparators):
                    yield row('semantics',node.lineno,name,'状态或阶段字段直接与数字比较，需确认编码来源。',
                              '仅对该状态码补充内部业务常量，保留接口与存储编码。',
                              '核实映射前后的状态、未知值及历史兼容行为。')
            if isinstance(node,(ast.Module,ast.ClassDef)):
                owner=getattr(node,'name','')
                n=sum(isinstance(child,(ast.FunctionDef,ast.AsyncFunctionDef)) for child in node.body)
                if owner and n>=30:
                    yield large(node.lineno,owner,n)
                for sub in node.body:
                    if isinstance(sub,(ast.Assign,ast.AnnAssign)) and isinstance(sub.value,(ast.List,ast.Dict,ast.Set)):
                        target=sub.targets[0] if isinstance(sub,ast.Assign) else sub.target
                        if isinstance(target,ast.Name) and not target.id.startswith('__'):
                            yield shared(sub.lineno,(owner+'.' if owner else '')+target.id)
            if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
                if len(node.body)==1 and isinstance(node.body[0],ast.Return):
                    call=node.body[0].value
                    if isinstance(call,ast.Call) and call.args and not call.keywords and all(isinstance(a,ast.Name) for a in call.args):
                        if isinstance(call.func,ast.Attribute):
                            yield row('adapter',node.lineno,node.name,'只返回一次协作者调用的结果，参数为标识符。',
                                '先确认兼容契约与拦截器，若无独立职责再合并一层内部委托。','确认调用深度减少且外部接口未变化。')
                stack=[(node,0)]
                while stack:
                    sub,n=stack.pop()
                    if sub is not node and isinstance(sub,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
                        continue
                    depth=n+int(isinstance(sub,(ast.If,ast.For,ast.While,ast.Try,ast.With)))
                    if depth>=5:
                        yield row('nesting',sub.lineno,node.name,'控制结构嵌套至少五层，含 elif、上下文管理和异常保护。',
                                  '核对退出顺序，优先将一个纯前置条件移为守卫分支。','核对嵌套层次、边界与清理动作。')
                        break
                    stack.extend((child,depth) for child in ast.iter_child_nodes(sub))
        imports = [(node.lineno, node.module or "") for node in ast.walk(tree) if isinstance(node,ast.ImportFrom)]
        imports += [(node.lineno, alias.name) for node in ast.walk(tree) if isinstance(node,ast.Import)
                    for alias in node.names]
    else:
        clean=coupling.JAVA_MASK.sub(lambda m:'\n'*m[0].count('\n'),text)
        for m in re.finditer(r'\b([\w$]*(?:status|state|phase|stage))\s*(?:==|!=|[<>]=?)\s*[-+]?\d+\b',clean,re.I):
            yield row('semantics',clean.count('\n',0,m.start())+1,m[1],'状态或阶段字段直接与数字比较，需确认编码来源。',
                      '仅对该状态码补充内部业务常量，保留接口与存储编码。','核实映射前后的状态、未知值及历史兼容行为。')
        for m in re.finditer(r'\bstatic\s+(?!final\b)(?:[\w<>,.?]+\s+)([\w$]+)\s*(?:=|;)',clean):
            yield shared(clean.count('\n',0,m.start())+1,m[1])
        counts=Counter(fn.rpartition('.')[0] for _,_,fn in evolution._java(text))
        for c,n in counts.items():
            if n>=30:
                pos=re.search(r'\b(?:class|enum|record)\s+'+re.escape(c.rsplit('.',1)[-1])+r'\b',clean)
                yield large(clean.count('\n',0,pos.start())+1 if pos else 1,c,n)
    if coupling._role(path) not in ('领域','业务服务'):
        return
    infra = re.compile(r'\b(?:jdbc|DataSource|DriverManager|sqlite3|psycopg2|pymysql|socket|requests|urllib|HttpClient)\b',re.I)
    if path.endswith('.py'):
        line = min((n for n, module in imports if infra.search(module)), default=None)
    else:
        match = infra.search(clean)
        line = clean.count('\n',0,match.start())+1 if match else None
    if line:
        yield row('mixed',line,Path(path).stem,'业务层文件引用了数据库或网络设施名称。','核实调用语义，若业务规则受协议影响，先隔离一项外呼。','对比规则直接依赖的外部对象数量。')


def static(ctx,out):
    import clones,coupling
    paths=ctx.get('selected')
    selected=set(paths) if paths is not None else None
    data={p:t for p,t in sorted(ctx.get('after',{}).items()) if p.endswith(('.java','.py')) and
          not evolution.skip(p) and evolution.in_scope(p,ctx.get('paths')) and (selected is None or p in selected)}
    skipped,notes,rows=[],[],[]
    for module in (clones,coupling):
        try:
            rows+=module.analyze(data.items())
        except (ValueError,RecursionError,OverflowError,IndexError):
            notes.append(module.__name__+' 有解析降级，请按入口回读。')
    for path,text in data.items():
        rows.extend(_extra(path,text,skipped))
    issues,evidence,seq=[],[],Counter()
    for r in sorted(rows,key=lambda x:(x['path'],x['line'],x['kind'])):
        locations=[{k:r[k] for k in ('path','line','symbol')}]+r.get('peers',[])
        if ctx.get('symbol') and not any(evolution.matches(loc['symbol'],ctx.get('symbol')) for loc in locations):
            continue
        key=(r['kind'],r['path'],r['symbol'])
        seq[key]+=1
        r['action']=r['action'].replace('先为两端补等价测试','先核对两端等价场景').replace('并补测试','并核对场景')
        r.update(id=_ref(ctx['repo'],'Q',key,seq[key]),status='候选',evidence_ids=[])
        r['impact'],r['countercheck']=REVIEW[r['kind']]
        for i,loc in enumerate(locations):
            eid=_ref(ctx['repo'],'EQ',r['id'],i)
            evidence.append(dict(id=eid,**loc,version=ctx.get('snapshot') or ctx.get('target'),origin=ctx.get('source','分析快照')))
            r['evidence_ids'].append(eid)
        issues.append(r)
    L=['# 静态设计质量','',f"共扫描 {len(data)} 个 Java 和 Python 文件，得到 {len(issues)} 个候选。当前步骤不使用提交历史。完整定位见 [静态证据](code-health.json)。",'',
       '优先回读责任边界与调用场景。跨语言同名符号不自动连线。动态注入、框架运行时行为、业务同义异名、注释冲突和相似规则的例外由语义复核确认。范围外依赖可能使结果偏低。','']
    _table(L,'按类汇总',['维度','候选数'],[[LABELS[k],n] for k,n in Counter(i['kind'] for i in issues).items()])
    for r in issues[:ctx.get('top',15)]:
        L += [f"### {r['id']} · {LABELS[r['kind']]} · {_esc(r['symbol'])}",'',
              '- 位置　'+_esc(r['path'])+':'+str(r['line']),
              '- 观察　'+_esc(r['detail']),'- 影响假设　'+r['impact'],'- 反证核对　'+r['countercheck']]
        if r.get('peers'):
            L+=['- 相关位置　'+'、'.join(_esc(v['path'])+':'+str(v['line'])+' '+_esc(v['symbol']) for v in r['peers'])]
        L+=['']
    L+=['无法解析的文件共 '+str(len(skipped))+' 个。'+' '.join(notes)]
    d=dict(issues=issues,evidence=evidence,notes=notes,skipped=skipped,source_files=len(data),top=ctx.get('top',15))
    return _write(ctx,out,d,'code-health','code-health',L)


def advise(ctx,out,hot=None,quality=None,policy=None):
    from opportunities import plan
    d,L=plan(ctx,hot or {},quality or {},policy)
    return _write(ctx,out,d,'refactor-tasks','refactor-plan',L)
