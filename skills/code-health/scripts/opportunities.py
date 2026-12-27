"""Generate review-only, traceable task proposals from local observations."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re

TITLES={
    'duplicate':'核实并收敛一条重复规则',
    'cycle':'断开一条不必要的反向引用',
    'layer':'恢复一条被绕过的服务边界',
    'fanout':'隔离一组外部协作职责',
    'coupling':'分离一项独立演进的公共职责',
    'complexity':'抽出一个纯判断',
    'state':'缩小一处共享可变状态',
    'adapter':'核对并精简一层纯委托',
    'scale':'移出一个独立职责',
    'mixed':'隔离一次基础设施访问',
    'nesting':'简化一层嵌套',
    'naming':'明确内部业务动作或单位',
    'semantics':'消除一处位置歧义或重复阈值',
}


def _load(policy):
    def unique(items):
        d={}
        for k,v in items:
            if k in d:
                raise ValueError('优先级规则存在重复键')
            d[k]=v
        return d
    def read(path):
        doc=json.loads(Path(path).read_text(encoding='utf-8-sig'),object_pairs_hook=unique)
        if not isinstance(doc,dict):
            raise ValueError('优先级规则要求 JSON 对象')
        return doc
    base=read(Path(__file__).with_name('priority.json'))
    if policy:
        patch=read(policy)
        if set(patch)-set(base) or not re.fullmatch(r'[\w.-]{1,32}',str(patch.get('version',''))):
            raise ValueError('优先级规则需声明版本且只包含合法字段')
        base['version']=str(patch['version'])
        for group in ['weights','thresholds','items']:
            opts=patch.get(group,{})
            if not isinstance(opts,dict) or (group!='items' and set(opts)-set(base[group])):
                raise ValueError('未知优先级参数')
            base[group].update(opts)
    if any(type(x) is not int or abs(x)>1000 for k in ('thresholds','weights') for x in base[k].values()):
        raise ValueError('阈值与权重应为绝对值不超过 1000 的整数')
    t=base['thresholds']
    if not t['P0']>t['P1']>t['P2']:
        raise ValueError('阈值应遵循 P0 > P1 > P2')
    for key,row in base['items'].items():
        allowed={'impact','defects','risk','cost','confidence'}
        if not isinstance(row,dict) or set(row)-allowed or not re.fullmatch(r'[\w.-]{1,96}',key):
            raise ValueError('无效的发现编号或人工评分维度')
        if any(type(x) is not int or not (0<=x<=3) for x in row.values()):
            raise ValueError('人工评分应为 0 至 3 整数')
    return base


def _target(row):
    k,detail=row['kind'],row['detail']
    def number(pattern):
        m=re.search(pattern,detail)
        return int(m[1]) if m else None
    if k=='duplicate':
        return ('样本内相同结构的维护位置',len(row.get('peers',[]))+1,1,
                '逐一核实所列片段的输入、例外和副作用，只计已证实同义的独立定义，保留全部调用入口。')
    if k=='semantics' and '数值' in detail:
        return ('同一数值出现的独立源码行',number(r'出现在 (\d+)'),1,'核实所有行属于同一阈值后，按定义位置复算。')
    if k=='semantics' and '布尔' in detail:
        return ('内部实现的布尔形参数',number(r'存在 (\d+)'),1,'仅统计该方法内部实现，不计为兼容保留的旧签名。核实组合有共同业务含义。')
    if k in ('fanout','coupling'):
        n=number(r'扇[入出] (\d+)')
        return ('直接引用的工程文件数' if k=='fanout' else '依赖该文件的工程文件数',n,
                max(0,n-1) if n else None,'同一目录和版本范围重建静态引用图，避免把依赖转移成新的环。')
    if k=='complexity':
        n=number(r'计数 (\d+)')
        if n:
            return ('入口条件与短路计数',n,n-1,'比较该入口的计数，另核对提取后的总分支与调用深度不增加。')
        n=number(r'跨度 (\d+)')
        return ('入口物理跨度',n,n-1 if n else None,'按声明到末行比较，不能仅靠压行达标。')
    if k=='scale':
        n=number(r'声明了 (\d+)')
        return ('原类方法声明数',n,n-1 if n else None,'不计移入新职责的方法，但核实总包装层没有增加。')
    label={'cycle':'特定静态引用闭环','layer':'待核实的跨层引用','naming':'当前含糊标识符',
           'mixed':'该处直接依赖','state':'该处共享可变字段','nesting':'该处深嵌套结构','adapter':'该处纯委托层'}
    return (label.get(k,'指定位置命中的候选'),1,0,'只复核对应证据的这一处，按相同源码范围重新计数并检查调用关系，不能通过屏蔽规则达成。')


def _grade(row,history,together,policy):
    kind=row['kind']
    coupling=kind in ('layer','cycle','coupling','fanout','state','mixed')
    scores=dict(edits=min(5,history['edits']['count']) if history else 0,
                growth=min(5,history['growth']['count']) if history else 0,cochange=min(3,together),
                coupling=int(coupling),duplication=int(kind=='duplicate'),
                complexity=int(kind in ('complexity','scale','nesting')),
                impact=None,defects=None,confidence=2 if kind in ('cycle','duplicate') else 1,
                benefit=3 if kind=='duplicate' and together>=2 else 2 if kind in ('cycle','duplicate','layer') else 1,
                cost=1 if kind in ('naming','semantics','nesting','adapter') else 2,
                risk=2 if kind in ('cycle','duplicate','state','layer','coupling','mixed') else 1)
    scores.update(policy['items'].get(row['id'],{}))
    missing=[k for k,x in scores.items() if x is None]
    if not history:
        missing+=['提交频率和联动样本']
    terms={k:x*policy['weights'][k] for k,x in scores.items() if x is not None}
    total=sum(terms.values())
    level=next((key for key in ('P0','P1','P2') if total>=policy['thresholds'][key]),'P3')
    guard=''
    if level=='P0' and not (scores['impact']==3 and scores['defects'] and scores['confidence']>=2):
        level='P1'
        guard='未同时具备已确认重大影响、缺陷与中高置信，优先级最高 P1。'
    if scores['confidence']<=1 and level<'P2':
        level='P2'
        guard='业务适用性置信较低，先复核，最高 P2。'
    ordered=sorted(terms,key=lambda k:-abs(terms[k]))
    main='、'.join(k+f'{terms[k]:+d}' for k in ordered if terms[k]) or '无加权项'
    return dict(priority=level,score=total,factors=scores,contributions=terms,missing=missing,
                rationale=f'加权 {total} 分，{main}。'+guard)


def _loc(row):
    return {k:row[k] for k in ('path','symbol','line')}


def _review(ctx,hot,by_issue):
    events={ev['id']:ev for ev in hot.get('evidence',[])}
    reviews=[]
    seen=set()
    for key in ('growth','edits'):
        for rank,h in enumerate(hot.get(key,[]),1):
            path=h['path']
            marker=(key,path)
            if marker in seen:
                continue
            seen.add(marker)
            issues=by_issue[path]
            d=h[key]
            sample=[events[i] for i in d['evidence_ids'] if i in events]
            reasons=sorted({s for e in sample for s in (e['growth'] if key=='growth' else [e['edit']])})
            locations='growth_locations' if key=='growth' else 'old_locations'
            functions=sorted({loc['symbol'] for e in sample for loc in e[locations] if loc['symbol'] in e['methods']})
            links=[p for p in hot.get('pairs',[]) if p['kind']=='file' and path in (p['a'],p['b'])]
            check='先核对同改对象是否属于同一业务规则。' if links else '修改集中本身可符合单一职责。'
            if h['deleted']:
                outcome='暂不重构，文件已在所选历史中移除。'
            elif issues:
                outcome='复核结构疑点，再按收益决定是否进入重构。'
            else:
                outcome='暂不重构，缺少对应的静态证据。下次同类需求记录是否跨多处同步维护。'
            reviews.append(dict(path=path,rank=rank,kind=key,focus=rank==1 or bool(issues),
                candidate_ids=[r['id'] for r in issues],samples=[e['commit'] for e in sample],
                evidence_ids=d['evidence_ids'],signals=reasons,methods=functions,
                linked_files=[p['b'] if p['a']==path else p['a'] for p in links[:5]],
                explanation=check+'修复标题线索 '+str(h['fixes'])+' 次，不能据此认定故障。',decision=outcome))
    return sorted(reviews,key=lambda r:(r['rank']!=1,not r['focus'],r['rank'],r['path']))


def plan(ctx,hot,quality,policy=None):
    from quality import LABELS,_esc,_table,_ref
    p=_load(policy)
    by_path={x['path']:x for x in hot.get('files',[])}
    pairs={(x['kind'],x['a'],x['b']):x for x in hot.get('pairs',[])}
    tasks,by_issue=[],defaultdict(list)
    changes=defaultdict(list)
    for item in ctx.get('changes',[]):
        if not item.get('excluded'):
            changes[item['path']].append(item['id'])
    levels=['未定','低','中','高']
    for r in quality.get('issues',[]):
        kind=r['kind']
        locations=[_loc(r)]+r.get('peers',[])
        paths=sorted({x['path'] for x in locations})
        for path in paths:
            by_issue[path].append(r)
        h=max((by_path[x] for x in paths if x in by_path),key=lambda x:x['touches'],default={})
        functions=sorted({loc['path']+'::'+loc['symbol'] for loc in locations})
        linked=[pairs[(k,a,b)] for k,group in (('method',functions),('file',paths)) for a in group for b in group
                if a<b and (k,a,b) in pairs]
        together=max((pair['together'] for pair in linked),default=0)
        g=_grade(r,h,together,p)
        factors=g['factors']
        name,before,goal,how=_target(r)
        metric=dict(name=name,baseline=before,target=goal,method=how,
                    status='待验证目标' if before is not None else '需补采计数')
        benefit=(f'{name}，从 {before} 降至 {goal}。' if before is not None else '先逐处补采基线再设目标。')
        action=r['action']
        task_id=_ref(ctx['repo'],'T',r['id'])
        verify=['现有正常调用的入参与返回、持久化及消息不变','核对临界值、非法输入、重复请求与异常传播',
                r['benefit'].replace('复跑','建议下游验证')]
        scene=ctx['repo']+'-S-'+hashlib.sha256(('\x1f'.join([r['path'],r['symbol']])).encode('utf8','replace')).hexdigest()[:12]
        task=dict(id=task_id,task_id=task_id,issue_id=r['id'],scenario_id=scene,
            title=TITLES[kind],scenario=f"{r['symbol']} 相关调用或初始化路径，业务意图待复核",
            kind=kind,scope=locations,excluded_scope=['公共接口','数据格式','业务判定及例外','无关模块'],
            evidence_ids=r['evidence_ids']+h.get('evidence_ids',[]),
            change_ids=[c for path in paths for c in changes[path]],samples=h.get('samples',[]),
            history_path=h.get('path'),cochange=linked,current=r['detail'],problem_condition=r['impact'],
            root_cause='假设为'+LABELS[kind]+'影响职责边界或理解成本，需核对调用方。',
            counterevidence=r['countercheck'],impact_scope=paths,cost_of_inaction=r['impact'],
            steps=['在所列位置逐一核实业务含义、调用者和例外。',action,'先替换单个内部调用点，逐步比较行为。'],
            before=r['detail'],after=action,preserve='对外契约、数据、错误码、事务、消息及既有规则例外。',
            metric=metric,expected_benefit=benefit,estimated_cost=levels[factors['cost']],
            implementation_risk=levels[factors['risk']],severity='待确认' if not factors['impact'] else levels[factors['impact']],
            confidence=levels[factors['confidence']],preconditions=['核对反证和调用链，确认收益成立','确认原有行为与验证数据可取得'],
            dependencies=[],acceptance=verify+[benefit],verification=verify,
            rollback='任何契约或副作用不一致时，停止后续替换，按单个调用点回退，保留旧入口。',
            status='待语义复核',execution_allowed=False,**g)
        tasks.append(task)
    tasks.sort(key=lambda r:(r['priority'],-r['score'],r['factors']['cost'],r['id']))
    focus=_review(ctx,hot,by_issue)
    observe=[s for s in focus if not s['candidate_ids']]
    doc=dict(tasks=tasks,observe=observe,focus=focus,policy_version=p['version'],thresholds=p['thresholds'],weights=p['weights'],
             source_runs=dict(hotspots=hot.get('run_id'),quality=quality.get('run_id')),execution_allowed=False)
    L=['# 小步重构建议','',f"共有 {len(tasks)} 个候选任务。基线来自本次静态证据，目标仅在业务前提成立时适用。未实施任何变更。完整字段及全部任务见 [任务清单](refactor-tasks.json)。",'',
       '## 评分与边界','',
       '优先级按修改、扩展、联动、耦合、冗余、复杂度、收益、置信度、成本和实施风险加权。业务影响与缺陷只接受已复核的人工评分，未知项不贡献分值，风险保留待确认。实施优先级与业务严重程度分别列出。','',
       '阈值 '+_esc(json.dumps(p['thresholds']))+'。低于 P2 为 P3。P0 还需明确重大影响、缺陷及中高置信。低置信先复核，最高 P2。','']
    if focus:
        _table(L,'榜首与重点对象抽查',['榜次','位置','样本信号','实际触达方法','同改对象','样本提交','处置'],
            [[('扩展' if r['kind']=='growth' else '存量')+str(r['rank']),r['path'],'、'.join(r['signals']),
              '、'.join(r['methods'][:4]) or '未知','、'.join(r['linked_files']) or '未见稳定同改',
              ', '.join(c[:10] for c in r['samples']),r['decision']+r['explanation']] for r in focus])
    if not tasks:
        L+=['暂不重构。当前范围缺少可定位的结构疑点，先在下一次同类需求复核实际改动范围。','']
    for t in tasks[:ctx.get('top',15)]:
        L += [f"### {t['priority']} · {t['title']} · {t['id']}",'',
              '- 位置　'+'、'.join(_esc(i['path'])+':'+str(i['line'])+' '+_esc(i['symbol']) for i in t['scope']),
              '- 关联　'+t['issue_id']+'，历史样本 '+(', '.join(i[:10] for i in t['samples']) or '暂无'),
              '- 联动　'+('、'.join(_esc(q['a'])+' 与 '+_esc(q['b'])+' 同改 '+str(q['together'])+' 次' for q in t['cochange'][:3]) or '未见可复核同改样本'),
              '- 现状　'+_esc(t['before']),'- 代价　'+t['cost_of_inaction'],'- 反证　'+t['counterevidence'],
              '- 最小改动　'+_esc(t['after']),'- 保持　'+t['preserve'],
              '- 预期收益　'+t['expected_benefit']+t['metric']['method'],
              '- 评估　业务严重度 '+t['severity']+'，实施风险 '+t['implementation_risk']+'，成本 '+t['estimated_cost']+'，置信度 '+t['confidence'],
              '- 排序　'+t['rationale']+'缺失项 '+('、'.join(t['missing']) or '无'),
              '- 验收　'+'。'.join(t['verification']),'- 回退　'+t['rollback'],'']
    return doc,L
