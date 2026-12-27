#!/usr/bin/env python3
"""Copy the selected skill directories into an explicit installation root, without modifying existing files."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys

CONTAINERS = {"cline": ".cline", "codex": ".agents", "agents": ".agents",
              "claude": ".claude", "opencode": ".opencode"}
NAMES = tuple(d.name for d in sorted((Path(__file__).resolve().parent/'skills').iterdir()) if d.is_dir() and (d/'SKILL.md').is_file())
EXTRA = [n for n in ('_reverse_core','code-to-design') if (Path(__file__).resolve().parent/'skills'/n).is_dir()]

def contents(root):
    result={}
    for p in root.rglob("*"):
        if p.is_symlink(): raise SystemExit("拒绝复制符号链接 "+str(p))
        if '__pycache__' in p.parts or p.suffix=='.pyc':continue
        if p.is_file():result[p.relative_to(root)]=p.read_bytes()
    return result

def main():
    p=argparse.ArgumentParser(description="将 Code Insight 放入指定的安装目录。不会覆盖已有版本。")
    p.add_argument('--client',choices=sorted(CONTAINERS),default='cline',help='默认 cline')
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--project',type=Path,help='旧版兼容，指定安装根')
    g.add_argument('--dest',type=Path,help='独立技能安装目录，建议在业务仓外')
    p.add_argument('--scan',action='store_true',help='安装完成后运行一次本地扫描，输出初稿和索引')
    args=p.parse_args()
    if sys.version_info<(3,9):p.error("请使用 Python 3.9 或更新版本")
    base=Path(__file__).resolve().parent
    if args.dest and args.scan:p.error('独立安装不扫描业务代码。')
    if args.dest:
        if args.dest.is_symlink():p.error('目标目录不能是链接。')
        args.dest.mkdir(parents=True,exist_ok=True)
    root=(args.dest or args.project).resolve()
    if not root.is_dir() or root==base:p.error("需要已经存在的目标项目目录，不能指向解压目录自身。")
    dst=root if args.dest else root/CONTAINERS[args.client]/'skills'
    if dst.parent.is_symlink() or dst.is_symlink():p.error("目标路径为链接，请手工选择正确的项目。")
    missing=[]
    for name in list(NAMES)+EXTRA:
        src=base/'skills'/name
        target=dst/name
        if src.is_symlink() or (name in NAMES and not (src/'SKILL.md').is_file()):p.error("包内缺失或异常 "+name)
        files=contents(src)
        if target.is_symlink():p.error("目标已是链接 "+str(target))
        if target.exists():
            if not target.is_dir() or files!=contents(target):
                p.error("已有不同版本，请先保留本地改动并将原目录移出 Skills 目录，再重新运行。路径 "+str(target))
            print("保持现有版本",target)
        else:missing.append((src,target))
    for src,target in missing:
        shutil.copytree(src,target,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        print("已复制",target)
    if args.scan:
        from datetime import datetime
        launcher=dst/('code-insight' if 'code-insight' in NAMES else NAMES[0])/'scripts/run.py'
        report=root/'docs'/'reverse-design'/datetime.now().strftime('%Y%m%d-%H%M%S-%f')
        raise SystemExit(subprocess.call([sys.executable,'-I','-B',str(launcher),'--root',str(root),'--out',str(report),'--strategy','serial']))
    print('安装入口',', '.join(NAMES))
if __name__=='__main__': main()
