#!/usr/bin/env python3
"""Read local source and commit history, then rank refactoring leads. No network or build."""
import argparse, collections, json, os, re, sys
from pathlib import Path
sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE/'scripts'))
import clones, coupling, history

SKIP=set(""".git .hg .svn .gradle .mypy_cache .tox .pytest_cache __pycache__ .venv venv env build
target dist site-packages vendor node_modules .idea .vscode .agents .claude .cline .codex .opencode
.cursor .cache .next .ruff_cache .skills .terraform generated generated-sources""".split())
LABELS={'duplicate':'重复实现','naming':'业务命名','semantics':'语义表达','coupling':'依赖关系',
        'cycle':'依赖环','layer':'跨层依赖','fanout':'依赖面','complexity':'局部复杂度'}
def files(root,out,skip):
    paths=[]
    for folder,dirs,fs in os.walk(root,onerror=lambda err:skip.append({'path':os.path.relpath(err.filename,root),'reason':'不可读取'})):
        d=Path(folder)
        dirs[:]=sorted(x for x in dirs if x not in SKIP and not (d/x).is_symlink() and
                       d/x not in (HERE,out,root/'docs'/'reverse-design',HERE.parent/'log-retention',HERE.parent/'code-to-design')
                       and not (d/x/'.code-to-design-output').exists())
        for x in sorted(fs):
            p=d/x
            if p.suffix.lower() not in ('.java','.py') or p.is_symlink() or not p.is_file():continue
            if re.search(r'(?i)^(?:secrets?|passwords?|credentials?)[._-]',x):continue
            rel=p.relative_to(root).as_posix()
            try:
                if p.stat().st_size>2*1024*1024:raise OverflowError
                paths.append(rel)
            except (OSError,OverflowError) as e:
                skip.append({'path':rel,'reason':type(e).__name__})
    return paths

def sources(root,paths,skip):
    for p in paths:
        try:
            text=(root/p).read_text(encoding='utf-8-sig')
            if '\0' in text: raise ValueError()
            yield p,text
        except (OSError,ValueError) as ex:
            row={'path':p,'reason':type(ex).__name__}
            if row not in skip:skip.append(row)

def ordered(rows,key):
    return sorted((x for x in rows if x.get(key,0)>0),key=lambda x:(-x[key],-x.get('active_days',0),-x.get('touches',0),x['path']))

def signal(h,key):
    return h.get(key+'_commits',0)>=3 and h.get(key+'_days',0)>=2

def rank(issues,h):
    by_path={x['path']:x for x in h.get('files',[])}
    for r in issues:
        peers=[p['path'] for p in r.get('peers',[]) if 'path' in p]
        group=[by_path[p] for p in {r['path'],*peers} if p in by_path]
        hot=max(group,key=lambda g:(signal(g,'feature') or signal(g,'edit'),max(g['edit_commits'],g['feature_commits']),g['active_days'],g['touches'],g['path']),default={})
        edits=hot.get('edit_commits',0); feat=hot.get('feature_commits',0)
        repeated=signal(hot,'feature') or signal(hot,'edit')
        strong=r['kind'] in ('duplicate','cycle','layer')
        r['priority']='A' if repeated and strong else ('B' if repeated or strong else 'C')
        r['hot_path']=hot.get('path')
        r['touches']=hot.get('touches',0)
        r['history_signal']=('命中热点' if repeated else '未达提示线') if hot else '无该文件历史'
        r['basis']=dict(feature=feat,edits=edits,days=hot.get('active_days',0),commits=hot.get('shas',[])[:4])
    issues.sort(key=lambda r:(r['priority'],-r['touches'],r['path'],r['line'],r['kind']))
    for n,r in enumerate(issues,1):r['id']='Q%04d'%n
    return issues

def esc(v):
    return str(v).replace('&','&amp;').replace('<','&lt;').replace('>','&gt;').replace('`','&#96;').replace('[','&#91;').replace('|','&#124;').replace('\n',' ').replace('\r',' ')

def md(d):
    h=d['history']; issues=d['issues']; top=d['top']; L=[]
    def section(header,headers,rows):
        L.extend(['## '+header,''])
        if not rows:L.extend(['当前范围无可展示记录。','']);return
        for row in [headers,['---']*len(headers)]+rows[:top]:
            L.append('| '+' | '.join(esc(col) for col in row)+' |')
        L.append('')
    L.extend(['# 代码体检与重构建议 · 候选清单','',
              '扫描 '+str(d['source_files'])+' 个 Java / Python 文件，得到 '+str(len(issues))+' 项静态线索。每张表最多列 '+str(top)+' 项，完整结果保存在 [机器清单](code-health.json)。','',
              '## 历史范围','',f"读取最近 {d['days']} 天，取样上限 {d['limit']} 条。历史状态 {h['status']}，纳入统计的提交数 {h.get('commits',0)}。只统计已提交历史，当前目录用于静态分析。",''])
    for x in h.get('notes',[])+d['notes']:L.append('- '+esc(x))
    if h.get('excluded'):L.append('- 排除统计 '+esc(json.dumps(h['excluded'],ensure_ascii=False)))
    L+=['','需求信号来自提交标题，净扩展来自已有文件增删行数。存量编辑计含删行的修改提交，既可能是替换，也可能是纯删除。一个提交可命中多栏。提交数不等于需求数、缺陷数或开发投入。以下为排名，达到提示线才标为热点。','']
    dirs=h.get('directories',[]); fs=h.get('files',[])
    new_counts=collections.Counter(str(Path(f['path']).parent).replace(chr(92),'/') for f in fs if f['new_commits'])
    for x in dirs:
        x['new_files']=new_counts[x['path']]

    section('目录 · 需求信号与存量变更',['目录','涉及文件','新增文件数','触达','需求信号','存量编辑','增加行','删除行'],
            [[x[k] for k in ('path','files','new_files','touches','feature_commits','edit_commits','adds','deletes')] for x in
            sorted(dirs,key=lambda x:(-max(x['feature_commits'],x['edit_commits']),-x['touches'],x['path']))])
    for header,key in [('新增需求信号','feature_commits'),('存量反复编辑','edit_commits'),('净扩展线索','growth_commits')]:
        rows=[]
        for x in ordered(fs,key):
            sig=key.split('_')[0]
            rows.append([x['path'],x[key],x['touches'],x[sig+'_days'],x['new_commits'],x['adds'],x['deletes'],
                         '是' if signal(x,sig) else '否',', '.join(x[sig+'_shas'][:3])])
        section(header,['文件','该类提交','总触达','活跃天','新增文件提交','增行','删行','达提示线','样例提交'],rows)
    section('方法级抽样',['历史文件','方法','命中提交','抽样数','样例提交'],
            [[x['path'],x['symbol'],x['hits'],x['sampled'],', '.join(x['shas'][:4])] for x in d['methods']])
    L+=['仅列出历史样本中至少两次命中的方法。取最多 8 个文件、每个至多 5 个样例提交，以当时版本新增或替换的行核对。纯删除、路径变更和无法识别的函数不计命中，抽样数为尝试数。','']
    section('经常一起变动的文件',['文件 A','文件 B','同改次数','共同变更占并集','样例提交'],
            [[x['a'],x['b'],x['together'],'%.1f%%'%(x['confidence']*100),', '.join(x['shas'][:3])] for x in h.get('pairs',[])])
    L+=['共同变化只能说明需要核对业务边界。同步修改测试、契约与实现可能完全合理。','',
        '## 小步重构候选','',
        '同一文件的需求信号或存量编辑任一项至少 3 次，且该项跨至少 2 个活跃日，作为热点提示。A 为热点与重复、环依赖或跨层线索叠加，B 为只命中其中一类，C 为其他待复核项。排序仅决定先看哪里。','']
    if not issues:L+=['未检出规则匹配项。仍需检查需求集中区域、同改原因、规则分散和业务术语。','']
    for r in issues[:top]:
        b=r['basis']
        L+=[f"### {r['id']} · {r['priority']} · {esc(LABELS.get(r['kind'],r['kind']))} · {esc(r['symbol'])}",'',
            '- 位置　'+esc(r['path'])+':'+str(r['line'])]
        if r.get('peers'):
            L+=['- 关联　'+'、'.join(esc(x['path'])+':'+str(x.get('line',1))+' '+esc(x.get('symbol','')) for x in r['peers'][:6])]
        if r.get('hot_path'):
            L+=[f"- 历史　{esc(r['hot_path'])} · {r['history_signal']}，需求信号 {b['feature']} 次，存量编辑 {b['edits']} 次，活跃 {b['days']} 天。样例 {', '.join(b['commits'])}"]
        else:L+=['- 历史　无可用的对应文件历史，不能据此判断发生频率。']
        L+=['- 观察　'+esc(r['detail']),'- 最小改动　'+esc(r['action']),'- 收益与复核　'+esc(r['benefit']),'']
    L+=['## 验证边界','',f"跳过或无法读取 {len(d['skipped'])} 项。静态检查结果须结合需求、代码与已有测试复核。优先重放变更前测试，再对比同一场景的响应、落库、消息和异常副作用。不要把预测当作实测。",'']
    return '\n'.join(L)

def main():
    p=argparse.ArgumentParser(description='只读分析代码质量、需求与存量热点、共同变更和重构机会')
    p.add_argument('--root',type=Path,default=Path.cwd())
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--days',type=int,default=180)
    p.add_argument('--limit',type=int,default=1500)
    p.add_argument('--top',type=int,default=15)
    p.add_argument('--no-history',action='store_true')
    a=p.parse_args()
    root=a.root.resolve(); out=a.out.resolve()
    if min(a.days,a.limit,a.top)<1 or not root.is_dir() or root==out or out in root.parents or a.out.is_symlink():
        p.error('请选择源目录和另一个输出目录，天数、条数和展示上限需为正整数。')
    if any((out/name).exists() or (out/name).is_symlink() for name in ('code-health.md','code-health.json')):
        p.error('已有同名结果，请使用新目录。')
    skip=[];notes=[];issues=[];fs=files(root,out,skip)
    h={'status':'unavailable','notes':['按要求关闭历史统计。']}
    if not a.no_history:
        try:h=history.scan(root,a.days,a.limit,set(fs))
        except Exception as e:h={'status':'unavailable','notes':['历史统计异常 '+type(e).__name__+'，保留静态部分。']}
    sampled=[]
    if h.get('files'):
        try:
            import methods
            sampled=methods.sample(root,h)
        except Exception as e:notes.append('方法抽样不可用 '+type(e).__name__)
    for mod in (coupling,clones):
        try:issues.extend(mod.analyze(sources(root,fs,skip)))
        except Exception as e:notes.append(mod.__name__+' 模块未完成 '+type(e).__name__)
    data=dict(version='1.0',source_files=len(fs),history=h,methods=sampled,issues=rank(issues,h),skipped=skip,notes=notes,
              top=a.top,days=h.get('days',a.days),limit=h.get('limit',a.limit))
    out.mkdir(parents=True,exist_ok=True)
    for filename,content in (('code-health.md',md(data)),('code-health.json',json.dumps(data,ensure_ascii=False,indent=2)+'\n')):
        with (out/filename).open('x',encoding='utf8') as f:f.write(content)
    print(json.dumps(dict(source_files=len(fs),issues=len(issues),history=h['status'],notes=notes,
                         priorities=dict(collections.Counter(r['priority'] for r in issues))),ensure_ascii=True))
if __name__=='__main__':main()
