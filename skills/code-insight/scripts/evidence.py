#!/usr/bin/env python3
"""Page through the local evidence list and check a design document."""
import argparse, hashlib, json, re, sys
from pathlib import Path

def records(out):
    with (out/'evidence.jsonl').open(encoding='utf-8') as f:
        for line in f: yield json.loads(line)

def find(a):
    kinds=set(a.kind.split(',')) if a.kind else set()
    count=0
    for r in records(a.out):
        if kinds and r['kind'] not in kinds: continue
        if a.changed and r['change']=='-': continue
        if a.path and a.path.casefold() not in r['path'].casefold(): continue
        if a.match and a.match.casefold() not in ' '.join(str(v) for v in r.values()).casefold(): continue
        count+=1
        if a.offset<count<=a.offset+a.limit: print(json.dumps(r,ensure_ascii=False))
    print(json.dumps({'matches':count,'end':min(count,a.offset+a.limit),'has_more':count>a.offset+a.limit}))

def outline(a):
    """Render the bundled delivery spec to stdout without touching the report."""
    spec = Path(__file__).resolve().parents[1]/"references"/"output.md"
    inventory = json.loads((a.out/"inventory.json").read_text(encoding="utf8"))
    print("# 软件设计文档\n")
    if inventory["total"]:
        print("<!-- 待填写 逐项核实 evidence.jsonl 并引用真实 E 编号。 -->\n")
    if inventory["counts"].get("table"):
        print("<!-- 待填写 已发现表线索，提供 erDiagram 或说明 ER 图证据不足的原因。 -->\n")
    for section in re.split(r"(?m)(?=^#{2,3} )",spec.read_text(encoding="utf8"))[1:]:
        title, _, guidance = section.partition("\n")
        print(title + "\n")
        print("<!-- 待填写 " + guidance.strip() + " -->\n")
        if "DFx" in title and (a.out/"log-retention.md").is_file():
            print("[日志老化专项](log-retention.md)\n")
        if "代码质量" in title:
            for file,label in (("code-health.md","体检证据"),("refactor-plan.md","小步重构建议")):
                if (a.out/file).is_file():
                    print(f"[{label}]({file})\n")


def check(a):
    p=a.out/('design-draft.md' if a.draft else 'design.md')
    if not p.exists(): raise SystemExit('缺少 '+p.name)
    doc=p.read_text(encoding='utf-8')
    m=json.loads((a.out/'inventory.json').read_text(encoding='utf-8'))
    errs=[]; notes=[]
    if not a.draft and '<!-- 待填写' in doc:errs.append('请完成提纲中所有待填写项')
    for label in ('设计思路','接口','逻辑视图','开发视图','过程视图','物理视图','场景视图','异常','数据设计','DFx','验证'):
        if not re.search(r'(?im)^#{1,5} [^\n]*'+label,doc):errs.append('缺少标题 '+label)
    if not a.draft and ('逆向设计初稿' in doc or '尚需助手回读' in doc):
        errs.append('不可直接把自动初稿作为成稿')
    if len(re.findall(r'(?m)^```',doc))%2: errs.append('代码围栏未配对')
    diagrams=re.findall(r'(?ms)^```mermaid[ \t]*\n(.*?)^```[ \t]*$',doc)
    if len(diagrams)!=len(re.findall(r'(?m)^```mermaid',doc)):errs.append('图块围栏不完整')
    for i,d in enumerate(diagrams):
        if len(d.splitlines())<2:errs.append('空图 '+str(i+1))
    if not a.draft:
        for title in ('逻辑视图','过程视图','开发视图','物理视图','场景视图'):
            section=re.search(r'(?ms)^#{1,5} [^\n]*'+title+r'[^\n]*\n(.*?)(?=^#{1,5} |\Z)',doc)
            if section and '```mermaid' not in section[1] and '证据不足' not in section[1] and '不适用' not in section[1]:
                errs.append(title+' 缺少图形或证据不足原因')
        if m['counts'].get('table') and not any('erDiagram' in d for d in diagrams) and not re.search('ER 图.{0,10}(证据不足|不适用)',doc):
            errs.append('存在表线索，应提供 ER 图或说明 ER 图证据不足')
    ids=set(re.findall(r'(?<![A-Za-z0-9_])E[0-9]{6,}(?![0-9])',doc))
    if not ids and m['total'] and not a.draft:errs.append('缺少证据编号')
    if not ids and m['total']:notes.append('未找到 E 编号')
    for r in records(a.out):ids.discard(r['id'])
    if ids:errs.append('无法定位证据 '+', '.join(sorted(ids)[:10]))
    if 'summary' in m['logs']:
        if not (a.out/'log-retention.md').is_file() or 'log-retention.md' not in doc:
            errs.append('缺少日志附件或正文链接')
        data=json.loads((a.out/'log-retention.json').read_text(encoding='utf-8'))
        known={r['id'] for r in data['findings']}
        if known:
            prefix=re.match(r'^\D+',sorted(known)[0])
            if prefix:
                cited=set(re.findall(r'(?<![A-Za-z0-9_])'+re.escape(prefix[0])+r'[0-9]{3,}',doc))
                if cited-known:errs.append('未知日志编号 '+str(sorted(cited-known)[:10]))
    if 'summary' in m.get('health',{}):
        if 'code-health.md' not in doc or not (a.out/'code-health.md').is_file():errs.append('缺少体检清单或链接')
        if not a.draft:
            plan=a.out/'refactor-plan.md'
            if not plan.is_file() or 'refactor-plan.md' not in doc:
                errs.append('缺少独立重构建议或链接')
            else:
                body=plan.read_text(encoding='utf8')
                for term in ('热点','收益','验证'):
                    if term not in body:errs.append('重构建议缺少'+term)
                known={r['id'] for r in json.loads((a.out/'code-health.json').read_text(encoding='utf8'))['issues']}
                missing=set(re.findall(r'(?<![A-Za-z0-9_])Q[0-9]{4,}',body))-known
                if missing:errs.append('未知体检编号 '+str(sorted(missing)[:10]))
    if a.root:
        root=a.root.resolve()
        for f in m['files']:
            path=(root/f['path']).resolve()
            if root not in path.parents or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=f['sha256']:
                errs.append('原文件已变化 '+f['path'])
    print(json.dumps({'document':p.name,'diagrams':len(diagrams),'status':'failed' if errs else 'ok','errors':errs[:20],
          'notes':notes+['仅检查结构、证据编号与链接，图形渲染和语义需另核实。']},ensure_ascii=False,indent=2))
    if errs:raise SystemExit(1)

if __name__=='__main__':
    if hasattr(sys.stdout,'reconfigure'):sys.stdout.reconfigure(encoding='utf8')
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest='cmd',required=True)
    f=subs.add_parser('find',help='筛选候选，可组合使用多个条件')
    c=subs.add_parser('check',help='检查成稿，--draft 检查初稿')
    o=subs.add_parser('outline',help='按交付规范输出本次设计提纲，不覆盖文件')
    for sub in (f,c,o): sub.add_argument('out',type=Path)
    f.add_argument('--kind',help='逗号分隔的条目类型')
    f.add_argument('--path',help='文件路径片段')
    f.add_argument('--match',help='关键词或证据编号')
    f.add_argument('--changed',action='store_true')
    f.add_argument('--limit',type=int,default=40)
    f.add_argument('--offset',type=int,default=0)
    c.add_argument('--draft',action='store_true')
    c.add_argument('--root',type=Path,help='可选复查已读文件的 SHA-256')
    args=parser.parse_args()
    {'check':check,'find':find,'outline':outline}[args.cmd](args)
