"""Plan only the requested work. No analysis modules imported here."""
import argparse
from pathlib import Path
import re

# The report schema remains compatible across packaging-only releases.
VERSION='2.0.0'
PACKAGE_VERSION=Path(__file__).with_name('VERSION').read_text(encoding='ascii').strip()
PLANS={'full':['hotspots','quality','logs','design','dfx','advise'],
       'design':['design'],'views':['design'],'quality':['quality'],'logs':['logs'],'hotspots':['hotspots'],
       'advise':['hotspots','quality','advise'],'dfx':['dfx'],'hot-dfx':['hotspots','dfx']}
TITLES=dict(design='设计取证与绘图',hotspots='历史热点',quality='静态质量',advise='重构建议',dfx='DFx 判定',logs='日志老化')
DIMENSIONS={'security':'安全性|隐私|鉴权|权限|安全编码|参数校验','audit':'审计','diagnosis':'定位|生产默认日志|诊断|可维护性',
            'retention':'日志老化|日志留存','upgrade':'升级|继承|回退兼容','globalization':'全球化|时区|夏令时|中英文|语言资源',
            'ipv6':'ipv6|双栈','reliability':'可靠性|可用性','performance':'性能|大规格','evolution':'扩展性|演进性','operations':'可运维|可测试|可观测'}
def infer(a):
    s=(a.ask or '').lower().strip()
    if not a.strategy:
        a.strategy=('static' if re.search('仅静态|只做静态|仅取证|只做机器取证|跳过语义复核',s) else
                    'serial' if re.search('串行|不并行|不要并行|serial|单代理',s) else
                    'swarm' if re.search('强制并行|swarm|多代理',s) else
                    'auto' if re.search('自动|auto',s) else 'swarm')
    width=re.search(r'(?:并发(?:数|上限)?|每批|并行)[为设到最多至 ：:=]*(\d+)|(\d+)\s*(?:个)?(?:子\s*)?(?:agent|并发|并行)',s)
    if a.concurrency is None:
        a.concurrency=int(width.group(1) or width.group(2)) if width else 5
    if not 1<=a.concurrency<=5:raise ValueError('并发数应在 1 到 5 之间。')
    a.explain=a.explain or bool(re.search('原因|成因|解释|为什么|根因',s))
    if s:
        if re.search('只.*(?:老化|留存)',s) and not re.search('dfx|热点',s):mode='logs'
        elif re.search('完整|一键全|全套|综合分析',s) and not re.search('只查|只分析|完整设计|只生成|完整详细设计',s):mode='full'
        elif re.search('只.*(?:设计|4\\s*\\+\\s*1)|详细设计|逆向设计',s):
            mode='views' if re.search(r'4\s*\+\s*1',s) and '设计' not in s else 'design'
        else:
            dims=[k for k,v in DIMENSIONS.items() if re.search(v,s)]
            hot=bool(re.search('热点|热区|频繁修改',s))
            if 'dfx' in s or dims:
                mode='hot-dfx' if hot else 'dfx'
                if dims and not a.dimension and ('只' in s or 'dfx' not in s):a.dimension=','.join(dims)
            elif re.search('重构|重新排序|复用上次',s) and not re.search('不做重构|不要重构',s):mode='advise'
            elif hot:mode='hotspots'
            elif re.search('静态|耦合|冗余|语义|质量|体检',s):mode='quality'
            elif re.search('老化|留存',s):mode='logs'
            else:raise ValueError('未识别任务，请选用明确的命令模式。')
        m=re.search(r'(\d+)\s*天',s)
        if m:a.days=int(m[1])
        m=re.search(r'(?:前|top)\s*(\d+)',s)
        if m:a.top=int(m[1])
        if not any([a.commit,a.base,a.range,a.rev,a.staged,a.unstaged,a.worktree]):
            if '本次提交' in s or '最近一次提交' in s:a.commit='HEAD'
            elif '未暂存' in s:a.unstaged=True
            elif '暂存区' in s:a.staged=True
            elif '本次变更' in s or '工作区' in s:a.worktree=True
            elif '相对' in s or '本次新增' in s or '本次' in s:a.scope='changes'
        if re.search('完整分析|完整逆向|全量|全工程',s) and not any([a.commit,a.base,a.range,a.staged,a.unstaged,a.worktree]):a.scope='all'
        if a.mode and a.mode!=mode:raise ValueError('请使用明确模式或 --ask 其中之一。')
        a.mode=mode
    if a.dimension and not a.mode:a.mode='dfx'
    a.dimensions=list(dict.fromkeys(x.strip().lower() for x in a.dimension.split(','))) if a.dimension else None
    if a.dimensions and (set(a.dimensions)-set(DIMENSIONS) or a.mode not in ('dfx','hot-dfx','full')):
        raise ValueError('维度仅用于 dfx、hot-dfx 或 full。可用值 '+','.join(DIMENSIONS))
    if min(a.days,a.limit,a.top,a.max_mib)<1:raise ValueError('限制值必须为正整数。')
    if (a.rev or a.base) and any([a.commit,a.range,a.staged,a.unstaged,a.worktree]):raise ValueError('请勿混用多种基线。')
    if a.scope=='all' and any([a.commit,a.range,a.staged,a.unstaged,a.worktree,a.base]):raise ValueError('显式全量与差异选择冲突。')
    if a.rev and a.scope=='changes' and not a.base:raise ValueError('指定版本的增量比较需要 --base，或改用 --commit。')
    a.path=[x.replace('\\','/').removeprefix('./').rstrip('/') for x in a.path if x not in ('.','./')]
    for x in a.path:
        if not x or x.startswith('/') or '..' in x.split('/') or ':' in x or any(ord(c)<32 for c in x):raise ValueError('请给仓库内相对路径。')
    if a.symbol and not re.fullmatch(r'[\w$.]+',a.symbol):raise ValueError('符号示例 SiteJob.syncDaily')
    if a.rules and not a.rules.is_dir():raise ValueError('公司规则目录不存在。')
    if a.policy and not a.policy.is_file():raise ValueError('优先级文件不存在。')
    return a

def parse(default,available):
    p=argparse.ArgumentParser(description='code-insight '+PACKAGE_VERSION+' · Java/Python 离线只读分析')
    p.add_argument('mode',nargs='?',choices=sorted(available))
    p.add_argument('--ask',help='中文任务，可搭配显式范围参数')
    p.add_argument('--strategy', choices=['swarm','auto','serial','static'],help='语义复核策略，默认 swarm')
    p.add_argument('--concurrency',type=int,help='每批 1 至 5 项，默认上限 5')
    p.add_argument('--host-slots',type=int,default=0,choices=range(6),help='宿主可用原生子 Agent 数，未声明时仅提供主助手串行计划')
    p.add_argument('--explain',action='store_true',help='需要语义解释热点原因')
    p.add_argument('--root',action='append',type=Path,help='工程根目录，可重复')
    p.add_argument('--out',type=Path,help='指定新的报告目录')
    p.add_argument('--scope',choices=['auto','changes','all'],default='auto')
    p.add_argument('--base','--mr-target',dest='base',help='合入分支，共同祖先到当前工作区或 --rev')
    p.add_argument('--rev','--branch',dest='rev',help='指定本地目标版本')
    g=p.add_mutually_exclusive_group()
    g.add_argument('--commit',help='提交及其第一父版本')
    g.add_argument('--range',help='两个明确端点 A..B')
    for name in ('staged','unstaged','worktree'):g.add_argument('--'+name,action='store_true')
    p.add_argument('--release',help='已发布 Tag 或 SHA，与开发基线分开记录')
    p.add_argument('--path','--module',dest='path',action='append',default=[])
    p.add_argument('--symbol','--scenario',dest='symbol',help='类、函数或场景入口 Class.method')
    p.add_argument('--dimension',help=','.join(DIMENSIONS))
    p.add_argument('--rules',type=Path,help='公司规则目录')
    p.add_argument('--policy',type=Path,help='重构优先级 JSON')
    p.add_argument('--reuse',type=Path,help='已有报告目录，校验哈希后复用')
    p.add_argument('--cache',type=Path,help='显式缓存目录，按仓库保存版本化报告副本')
    p.add_argument('--no-history',action='store_true')
    p.add_argument('--days',type=int,default=180)
    p.add_argument('--limit',type=int,default=1500)
    p.add_argument('--top',type=int,default=15)
    p.add_argument('--max-mib',type=int,default=2)
    p.add_argument('--version',action='version',version=PACKAGE_VERSION)
    a=infer(p.parse_args())
    a.mode=a.mode or default
    if a.mode not in available:raise ValueError('本独立包仅提供 '+', '.join(available))
    a.root=[r.expanduser().resolve() for r in (a.root or [Path.cwd()])]
    if any(not r.is_dir() for r in a.root) or len(set(a.root))!=len(a.root):raise ValueError('仓库路径不存在或重复。')
    return a
