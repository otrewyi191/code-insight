"""Append-only host handoff. The CLI never starts agents or sends model requests."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from snapshot import digest, sha, tree, worktree, git, allowed
from swarm_plan import SCHEMA, GUIDE, WORKER, batches, decide, read, reference, tasks_for
from swarm_protocol import Review, decode, require


def write_new(path, data):
    with path.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def reports(folder):
    if (folder / "collection.json").is_file():
        return [folder / r["dir"] for r in read(folder / "collection.json")["reports"]]
    return [folder]


def build(folder):
    records, tasks, catalogs = {}, [], {}
    options = None
    for d in reports(folder):
        run = read(d / "run.json")
        repo = run["repo"]
        require(repo not in records, "一个计划中仓库编号不能重复")
        if options is not None:
            require(options == run["review"], "跨仓调度参数不符")
        options = run["review"]
        records[repo] = dict(run_id=run["run_id"], mode=run["mode"], digest=digest(run))
        units, catalogs[repo] = tasks_for(d, run)
        tasks.extend(units)
    selected, width, reason = decide(options, tasks)
    plan = dict(schema=SCHEMA, records=records, tasks=tasks, options=options, selected=selected,
                reason=reason, width=width, batches=batches(tasks, width))
    return Review(plan, catalogs)


def prepare(folder):
    sub = reports(folder)
    run = read(sub[0] / "run.json")
    if len(sub) == 1 and run["mode"] == "hotspots" and not run["review"]["explain"]:
        return dict(requested=run["review"]["strategy"], selected="static", status="统计完成，无语义派发")
    plan = build(folder).plan
    area = folder / "swarm"
    area.mkdir()
    write_new(area / "plan.json", plan)
    return dict(requested=plan["options"]["strategy"], selected=plan["selected"],
                status={"static": "静态分析完成", "swarm": "待宿主原生派发", "serial": "待主助手串行复核"}[plan["selected"]],
                reason=plan["reason"], tasks=len(plan["tasks"]), dispatched=0)


def verify(folder, required=False):
    area = folder / "swarm"
    if not required and not area.exists() and not area.is_symlink():
        return
    require(area.is_dir() and not area.is_symlink() and area.resolve().parent == folder.resolve(),
            "协作目录缺失或链接异常")
    for entry in area.iterdir():
        require(not entry.is_symlink() and entry.is_file() and entry.resolve().parent == area.resolve(),
                "协作产物异常")
    state = build(folder)
    plan = decode((area / "plan.json").read_text(encoding="utf8"))
    require(digest(plan) == digest(state.plan), "任务计划已变化")
    names = {"plan.json"}
    for number, path in enumerate(sorted(area.glob("batch-*.json")), 1):
        require(path.name == f"batch-{number:06}.json", "批次不连续")
        event = decode(path.read_text(encoding="utf8"))
        state.apply(event)
        names.add(path.name)
    if (area / "merged.json").exists():
        merged = decode((area / "merged.json").read_text(encoding="utf8"))
        require(digest(merged) == digest(state.merge()), "合并结果与已验证回包不符")
        names.add("merged.json")
    require({p.name for p in area.iterdir()} == names, "协作目录混入未知文件")
    return state


def guard(folder, roots):
    """Compare the original mutable image, respecting the same scope and Git ignores."""
    mapping = {"R-" + sha(str(p))[:10]: p for p in roots}
    require(len(mapping) == len(roots) == len(reports(folder)), "请提供本次全部 --root")
    inputs = {}
    for d in reports(folder):
        run = read(d / "run.json")
        root = mapping.get(run["repo"])
        require(root and root.is_dir() and not folder.is_relative_to(root), "仓库不符或报告位于工程内")
        inputs[run["repo"]] = (d, root, run)
        stats = Counter()
        index = None
        if run.get("index_hash"):
            index = tree(root, "INDEX", stats)
            require(digest(index) == run["index_hash"], "暂存区已变化，请在新目录重新分析")
        if run["source"] != "WORKTREE" or run["comparison"] == "history":
            continue
        prefixes = run["parameters"]["paths"] if run["mode"] in ("quality", "advise") else None
        _, hashes, _ = worktree(root, run["parameters"]["max_mib"] * 1024**2, stats, prefixes)
        if index is not None:
            raw = git(root, "ls-files", "--others", "--exclude-standard", "-z", "--", ".")
            require(raw is not None, "无法核对未跟踪文件范围")
            known = set(index) | {p.decode("utf8", "replace") for p in raw.split(b"\0") if p}
            hashes = {k: v for k, v in hashes.items() if k in known}
        require(digest([hashes, run.get("index_hash")]) == run["snapshot"], "工作区已变化，请在新目录重新分析")
    return inputs


def packet(task, state, inputs, offset=0, limit=60):
    d, root, run = inputs[task["repo"]]
    refs = [r for key in task["evidence_ids"] for r in state.catalogs[task["repo"]][key]]
    for name in {ref["path"] for ref in refs}:
        require(allowed(name) and ":" not in name and Path(name).as_posix() == name, "任务路径越界")
        path = root / name
        require(path.resolve() == path.absolute() and path.resolve().is_relative_to(root), "拒绝链接路径")
    guides = [WORKER]
    if task["module"] != "counter":
        guides.append(reference(task["module"]))
    require(all(p.is_file() for p in guides), "缺少角色规范或专项参考")
    total = max(len(refs), len(task["rules"]), len(task["subjects"]))
    require(offset < total, "已超出任务范围")
    window = slice(offset, offset+limit)
    return dict(task, role="worker", mode=run["mode"], root=str(root), report=str(d),
                versions={k: run[k] for k in ("source", "target", "base", "release", "snapshot")},
                focus={k: run["parameters"][k] for k in ("paths", "symbol", "dimensions")},
                read_once=[str(p.resolve()) for p in guides], evidence=refs[window],
                evidence_ids=sorted({r["id"] for r in refs[window]}),
                rules=task["rules"][window], subjects=task["subjects"][window],
                next_offset=offset+limit if offset+limit < total else None,
                dependencies={k: state.results[k] for k in task["depends"]},
                correction="上次缺失、格式或工具错误，只返回本次任务完整 JSON" if task["attempt"] > 1 else "",
                tools=["Read", "只读查看指定 Git 对象"], constraints="只读、无递归、禁止写入或执行目标，只返回角色规范规定的一个 JSON 对象")


def cli(argv):
    parser = argparse.ArgumentParser(description="主助手的原生 Agent 交接工具。只做本地计划、核验与合并。")
    parser.add_argument("action", choices=["guide", "next", "submit", "merge"])
    parser.add_argument("report", type=Path, nargs="?")
    parser.add_argument("--root", action="append", type=Path, default=[])
    parser.add_argument("--role", choices=["main", "worker"], default="main")
    parser.add_argument("--batch", type=int)
    parser.add_argument("--task", help="查看当前批次的一项任务")
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--limit", type=int, default=60)
    parser.add_argument("--sent", type=int)
    parser.add_argument("--elapsed-ms", type=int)
    parser.add_argument("--tokens", type=int)
    parser.add_argument("--limited", action="store_true")
    args = parser.parse_args(argv)
    if args.action == "guide":
        print((WORKER if args.role == "worker" else GUIDE).read_text(encoding="utf8"))
        return
    require(args.role == "main", "子 Agent 禁止调度")
    require(args.report and args.root, "请提供报告和 --root")
    folder = args.report.resolve()
    require(not args.report.is_symlink(), "拒绝报告链接")
    from validate import check
    check(folder, review=False)
    state = verify(folder, True)
    inputs = guard(folder, [r.resolve() for r in args.root])
    area = folder / "swarm"
    require(not (area / "merged.json").exists(), "报告已合并，不可覆盖")
    number = len(state.rounds) + 1
    batch = state.ready()
    if args.action == "next":
        require(0 <= args.offset and 1 <= args.limit <= 500, "分页大小须在 1 至 500")
        if args.task:
            batch = [t for t in batch if t["task_id"] == args.task]
            require(batch, "本批次没有该任务")
        require(not args.offset or args.task, "翻页请指定 --task")
        data = dict(batch=number, dispatch="native" if state.width > 1 else "main",
                    tasks=[packet(t, state, inputs, args.offset, args.limit) for t in batch])
    elif args.action == "submit":
        require(args.batch == number and args.sent is not None, "请核对 --batch 与实际 --sent")
        for t in batch:
            packet(t, state, inputs)
        raw = sys.stdin.buffer.read(8*1024*1024 + 1)
        require(len(raw) <= 8*1024*1024, "回包过大")
        event = state.receive(decode(raw.decode("utf-8-sig")), batch=number, sent=args.sent,
                              elapsed_ms=args.elapsed_ms if args.elapsed_ms is not None else "unknown",
                              tokens=args.tokens if args.tokens is not None else "unknown", limited=args.limited)
        write_new(area / f"batch-{number:06}.json", event)
        data = dict(accepted=sorted(event["results"]), rejected=event["errors"], next_width=state.width)
    else:
        data = state.merge()
        write_new(area / "merged.json", data)
        data = dict(summary=data["summary"], path=str(area / "merged.json"))
    print(json.dumps(data, ensure_ascii=False))
