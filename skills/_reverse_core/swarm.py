"""Append-only host handoff. The CLI never starts agents or sends model requests."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from snapshot import digest, sha, tree, worktree, git, allowed
from swarm_plan import SCHEMA, GUIDE, WORKER, batches, decide, read, reference, tasks_for
from swarm_protocol import (IDENTITY, REPAIR_NOTE, correction_hint, Review, decode, display_ref,
                            reference_index, reference_names, require)
from swarm_metrics import parse_timings, validate_timings
from swarm_io import capture, clock_path, clock_read, clock_start, elapsed, export_batch, external, payload, write_new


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
    schema = options.get("schema", "1.0")
    require(schema in ("1.0", "1.1", "1.2", "1.3", SCHEMA), "不支持的协作协议")
    plan = dict(schema=schema, records=records, tasks=tasks, options=options, selected=selected,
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
        if state.schema != "1.0":
            if clock_read(area, number, state.plan) is not None:
                names.add(clock_path(area, number).name)
            else:
                require(event["elapsed_source"] != "next_to_submit", "缺少起始计时记录")
        state.apply(event)
        names.add(path.name)
    current = len(state.rounds) + 1
    if state.schema != "1.0" and clock_read(area, current, state.plan) is not None:
        require(state.ready(), "计时记录没有对应的任务")
        names.add(clock_path(area, current).name)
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
    catalog = state.catalogs[task["repo"]]
    index = reference_index(task, catalog)
    names = reference_names(index, catalog)
    refs = list(index.values())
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
    if limit is None:
        limit = total
    window = slice(offset, offset+limit)
    template = dict(task_id=task["task_id"])
    template.update({k: task[k] for k in IDENTITY})
    compact = dict(template, status="ok", items=[], topics={}, unknowns=[])
    correction = state.diagnostics.get(task["task_id"])
    if correction:
        correction = dict(correction, hint=correction_hint(correction["error"], correction["fields"]))
    template.update(status="ok", reviewed_paths=[], findings=[], unknowns=[])
    gaps = state.incomplete(task)
    rules = dispatch_rules()
    if task["attempt"] == 3:
        compact = None
        rules = ("本次仅用完整 reply_template，禁止 items 和 topics。原样复制五项身份，先写 task_id。"
                 "只回一个合法 JSON 对象。reviewed_paths 只写实际回读的 allowed_paths。"
                 'findings 示例 [{"claim":"入口发起任务","limits":"终态未核实","evidence":[{"ref":"实际编号","role":"support"}]}]。'
                 "引用本任务真实 evidence.ref。无发现时用空 findings 和非空 coverage 证据数组。"
                 "未覆盖写 partial 或 blocked，并填 unknowns。")
    if gaps:
        rules += "上游复核有缺口，查阅 incomplete_dependencies。只复核有证据的部分，最多标为 partial，在 unknowns 说明边界。"
        for form in filter(None, (template, compact)):
            form.update(status="partial", unknowns=["上游复核未完全覆盖，详见 incomplete_dependencies。"])
    return dict(task, role="worker", mode=run["mode"], root=str(root), report=str(d),
                versions={k: run[k] for k in ("source", "target", "base", "release", "snapshot")},
                focus={k: run["parameters"][k] for k in ("paths", "symbol", "dimensions")},
                read_once=[str(p.resolve()) for p in guides], reply_template=template, compact_template=compact,
                evidence=[dict(r, ref=display_ref(r, names)) for r in refs[window]],
                allowed_paths=sorted({r["path"] for r in refs[window]}),
                evidence_ids=sorted({r["id"] for r in refs[window]}),
                rules=task["rules"][window], subjects=task["subjects"][window],
                next_offset=offset+limit if offset+limit < total else None,
                dependencies={k: state.results[k] for k in task["depends"]
                              if k in state.results and state.results[k]["status"] != "blocked"},
                incomplete_dependencies=gaps,
                correction=correction,
                reply_rules=rules,
                tools=["Read", "只读查看指定 Git 对象"], constraints="只读、无递归、禁止写入或执行目标，只返回角色规范规定的一个 JSON 对象")


def dispatch_rules():
    return (GUIDE.parent / "swarm-dispatch.txt").read_text(encoding="utf8").strip()


def cli(argv):
    parser = argparse.ArgumentParser(description="主助手的原生 Agent 交接工具。只做本地计划、核验与合并。")
    parser.add_argument("action", choices=["guide", "next", "capture", "preflight", "submit", "merge"])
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
    parser.add_argument("--task-elapsed", nargs=2, action="append", default=[], metavar=("TASK_ID", "MS"),
                        help="宿主观测到的单项耗时，可重复")
    parser.add_argument("--task-window", nargs=3, action="append", default=[], metavar=("TASK_ID", "START_MS", "END_MS"),
                        help="同一时间基准下的任务开始和结束时刻，单位毫秒，可重复")
    parser.add_argument("--limited", action="store_true")
    parser.add_argument("--worker-output", action="store_true",
                        help="仅用于宿主能隔离单一回包路径的 next --exchange，默认只读")
    transport = parser.add_mutually_exclusive_group()
    transport.add_argument("--exchange", type=Path, help="新建本批任务目录，或按 task_id.json 读取回包")
    transport.add_argument("--reply-file", nargs=2, action="append", metavar=("TASK_ID", "FILE"),
                           help="直接读取宿主保存的单任务 JSON，可重复")
    transport.add_argument("--transcript", action="append", metavar="PATH",
                           help="读取宿主原始回答文本，支持多条独立 JSON。- 表示标准输入")
    transport.add_argument("--host-results", action="append", metavar="PATH",
                           help="读取宿主导出的本批最终回答 JSON 数组或 JSONL，含可选实测时间，- 表示标准输入")
    args = parser.parse_args(argv)
    require(not (args.task_elapsed or args.task_window) or args.action in ("capture", "preflight", "submit"),
            "单任务计时仅用于 capture、preflight 与 submit")
    require(not args.worker_output or (args.action=="next" and args.exchange),
            "--worker-output 仅用于 next --exchange")
    require(not args.exchange or args.action in ("next", "capture", "preflight", "submit"), "此命令不使用交接目录")
    require(not (args.reply_file or args.transcript or args.host_results) or args.action in ("preflight", "submit"),
            "此命令不接收回包文件")
    if args.action == "guide":
        body = (WORKER if args.role == "worker" else GUIDE).read_text(encoding="utf8")
        print(body.replace("{{DISPATCH_RULES}}", dispatch_rules()))
        return
    require(args.role == "main", "子 Agent 禁止调度")
    require(args.report and args.root, "请提供报告和 --root")
    folder = args.report.resolve()
    require(not args.report.is_symlink(), "拒绝报告链接")
    from validate import check
    check(folder, review=False)
    state = verify(folder, True)
    roots = [r.resolve() for r in args.root]
    inputs = guard(folder, roots)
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
        if args.exchange:
            require(not args.task and not args.offset, "导出完整批次时不能分页")
            scratch = external(args.exchange, folder, roots)
            packets = [packet(t, state, inputs, limit=None) for t in batch]
            tasks = export_batch(scratch, packets, args.worker_output) if packets else []
        else:
            tasks = [packet(t, state, inputs, args.offset, args.limit) for t in batch]
        if batch and state.schema != "1.0":
            clock_start(area, number, state.plan)
        data = dict(batch=number, dispatch="native" if state.width > 1 else "main", tasks=tasks)
    elif args.action == "capture":
        require(args.exchange and args.batch == number and batch, "capture 需要当前 --batch 和 --exchange")
        data = capture(external(args.exchange, folder, roots), batch, args.task, folder, roots,
                       parse_timings(args.task_elapsed, args.task_window))
    elif args.action in ("preflight", "submit"):
        require(args.batch == number and batch, "请核对 --batch 与就绪任务")
        for t in batch:
            packet(t, state, inputs)
        issues = []
        timings = parse_timings(args.task_elapsed, args.task_window)
        replies = payload(args, batch, folder, roots, issues, timings)
        if args.action == "preflight":
            event = state.inspect(replies)
            keys = {t["task_id"] for t in batch}
            cap = len(batch) if state.width > 1 else 0
            sent = args.sent if args.sent is not None else cap
            require(0 <= sent <= cap, "派发数无效")
            validate_timings(timings, keys, sent, event["results"].keys() if cap else set())
        else:
            require(args.sent is not None, "请提供实际 --sent")
            duration, source = elapsed(args.elapsed_ms, clock_read(area, number, state.plan))
            event = state.receive(replies, batch=number, sent=args.sent, elapsed_ms=duration,
                                  task_timings=timings,
                                  elapsed_source=source, tokens=args.tokens if args.tokens is not None else "unknown",
                                  limited=args.limited)
            write_new(area / f"batch-{number:06}.json", event)
        data = dict(accepted=sorted(event["results"]), rejected=event["errors"],
                    diagnostics=event.get("diagnostics", {}), next_width=state.width, batch=number)
        data["repairs"] = {key:REPAIR_NOTE for key in event.get("repairs", {})}
        data["incomplete_dependencies"] = {t["task_id"]:gaps for t in batch if (gaps := state.incomplete(t))}
        data["parse_errors"] = issues
        data["timed_tasks"] = sorted(timings)
        data["untimed_rejections"] = sorted(event["errors"].keys() - timings.keys())
        data["hints"] = {k:correction_hint(code, data["diagnostics"].get(k, []))
                         for k,code in event["errors"].items()}
        if args.action == "preflight":
            data["valid"] = not event["errors"] and not issues
            if not data["valid"]:
                print(json.dumps(data, ensure_ascii=False))
                raise SystemExit(1)
        else:
            data.update(elapsed_ms=event["elapsed_ms"], elapsed_source=source)
    else:
        data = state.merge()
        write_new(area / "merged.json", data)
        data = dict(summary=data["summary"], path=str(area / "merged.json"))
    print(json.dumps(data, ensure_ascii=False))
