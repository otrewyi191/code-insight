"""Local host exchange. Workers retain read-only privileges."""
import json
import os
from pathlib import Path
import sys
import time

from snapshot import digest
from swarm_protocol import IDENTITY, ReplyError, decode, require
from swarm_host import import_results
from swarm_transcript import transcript
from swarm_metrics import validate_timings

MAX_BYTES = 8 * 1024 * 1024


def write_new(path, data, *, sort=True):
    with path.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(json.dumps(data, ensure_ascii=False, sort_keys=sort, indent=2) + "\n")


def clock_path(area, number):
    return area / f"start-{number:06}.json"


def clock_start(area, number, plan):
    path = clock_path(area, number)
    if not path.exists():
        write_new(path, dict(batch=number, plan=digest(plan), started_ms=time.time_ns() // 1000000))


def clock_read(area, number, plan):
    path = clock_path(area, number)
    if not path.exists():
        return None
    data = decode(path.read_text(encoding="utf8"))
    stamp = data["started_ms"]
    require(type(stamp) is int and stamp > 0 and type(data["batch"]) is int and
            data == dict(batch=number, plan=digest(plan), started_ms=stamp), "计时记录与批次不匹配")
    return stamp


def elapsed(override, start):
    if override is not None:
        return override, "host"
    now = time.time_ns() // 1000000
    if start is None or now < start:
        return "unknown", "unknown"
    return now - start, "next_to_submit"


def external(path, folder, roots):
    require(not path.is_symlink() and Path(os.path.abspath(path)) == path.resolve(), "交接路径不能包含链接或回退")
    path = path.resolve()
    require(not any(path.is_relative_to(p) for p in [folder, *roots]), "交接文件必须在业务仓和报告目录之外")
    return path


def dispatch(packet, path):
    instructions = f"用 Read 读取任务文件 {path} 和 read_once 的规范。禁止再派发或执行工程。"
    if packet["delivery"] == "single_file":
        instructions += f"仅当宿主已限制单文件写权限时，将回包一次新建到 {packet['reply_path']}，禁止覆盖或写其他文件。无此权限则只回传。"
    else:
        instructions += "只读复核，禁止写文件。"
    if packet.get("correction"):
        instructions += packet["correction"]["hint"]
    return instructions + packet["reply_rules"]


def export_batch(scratch, packets, worker_output=False):
    """Only an explicitly scoped host may provide a single write-once reply destination."""
    try:
        scratch.mkdir(mode=0o700)
    except FileExistsError:
        raise ValueError("swarm next --exchange 必须指定全新且尚不存在的目录，请为本批另选路径") from None
    tasks = []
    for packet in packets:
        key = packet["task_id"]
        path = scratch / (key + ".task.json")
        packet.update(reply_path=str(scratch / (key + ".json")),
                      delivery="single_file" if worker_output else "readonly")
        if worker_output:
            packet["tools"].append("仅可新建 reply_path 指定的单一文件")
            packet["constraints"] = "工程与报告只读。仅限宿主隔离的 reply_path 单次新建。禁止递归调度或执行工程。"
        packet["dispatch_prompt"] = dispatch(packet, path)
        write_new(path, packet, sort=False)
        tasks.append(dict(task_id=key, attempt=packet["attempt"], packet=str(path),
                          dispatch_prompt=packet["dispatch_prompt"], reply=packet["reply_path"]))
    return tasks


def read_external(path, folder, roots, remaining):
    path = external(Path(path), folder, roots)
    require(path.is_file() and path.stat().st_nlink == 1, "回包必须是独立普通文件")
    with path.open("rb") as stream:
        raw = stream.read(remaining + 1)
    require(len(raw) <= remaining, "回包过大")
    return raw


def capture(scratch, batch, key, folder, roots, timings):
    """Host callback, invoked once per native completion. Never execute or interpolate text."""
    tasks = {t["task_id"]:t for t in batch}
    require(key is None or key in tasks, "请核对本批 --task")
    raw = sys.stdin.buffer.read(MAX_BYTES+1)
    require(len(raw) <= MAX_BYTES, "回包过大")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        raise ValueError("原始回答必须是有效 UTF-8") from None
    data, issues = {}, []
    if text.strip():
        if key is not None and "{" not in text:
            issues.append(dict(source=1, line=1, column=1, task_id=key))
        else:
            transcript(text, tasks.keys(), data, issues)
        require(len(issues) + sum(not isinstance(obj, ReplyError) for obj in data.values()) == 1,
                "capture 每次只接收一个任务的回答")
    else:
        require(key and timings, "无回包时请提供 --task 与任务实测时间")
    if key is None:
        require(len(data)==1, "无法确定任务编号，请由宿主传入 --task")
        key = next(iter(data))
    require(not data or key in data, "回答与宿主指定的任务不符")
    require(not timings or set(timings) == {key}, "计时记录必须与本次 capture 任务相同")
    validate_timings(timings, {key}, 1, set())
    path = scratch / (key+".json")
    packet = decode(read_external(scratch/(key+".task.json"), folder, roots, MAX_BYTES).decode("utf8"))
    require(packet.get("reply_path")==str(path) and all(packet[k]==tasks[key][k] for k in IDENTITY),
            "交接目录与本批任务或尝试次数不符")
    try:
        require(not path.exists() and not path.is_symlink(), "任务回包已存在，禁止覆盖")
        if timings:
            record = {k:tasks[key][k] for k in IDENTITY}
            write_new(scratch/(key+".time.json"), dict(record,timing=timings[key]))
        if issues:
            # Preserve line positions for the regular per-file JSON diagnostics.
            with path.open("x",encoding="utf8",newline="") as stream:
                stream.write(text)
        elif data:
            write_new(path,data[key])
    except FileExistsError:
        raise ValueError("任务回包或计时已存在，禁止覆盖") from None
    return dict(captured=key, has_reply=bool(data or issues), timed=bool(timings), parse_errors=issues, validated=False)


def load_timings(scratch, batch, folder, roots, timings):
    """Host timing sidecars survive malformed replies, empty output, and retries."""
    for t in batch:
        key = t["task_id"]
        path = scratch / (key+".time.json")
        if not path.exists() and not path.is_symlink():
            continue
        entry = decode(read_external(path,folder,roots,4096).decode("utf8"))
        require(type(entry) is dict and set(entry) == set(IDENTITY) | {"timing"} and
                all(type(entry[k]) is type(t[k]) and entry[k] == t[k] for k in IDENTITY),
                "交接计时的任务身份或尝试次数不符")
        require(key not in timings, "本批任务已有 capture 计时，不能重复传入")
        validate_timings({key:entry["timing"]}, {key}, 1, set())
        timings[key] = entry["timing"]


def payload(args, batch, folder, roots, issues, timings):
    keys = {t["task_id"] for t in batch}
    sources = args.transcript or args.host_results
    if sources:
        remaining, data, offset = MAX_BYTES, {}, 0
        require(sources.count("-") <= 1, "标准输入只能读取一次")
        for number, path in enumerate(sources, 1):
            if path == "-":
                raw = sys.stdin.buffer.read(remaining + 1)
            else:
                raw = read_external(path, folder, roots, remaining)
            remaining -= len(raw)
            require(remaining >= 0, "回包过大")
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeError:
                raise ValueError("原始回答必须是有效 UTF-8") from None
            if args.host_results:
                offset = import_results(text, batch, data, issues, timings, offset)
            else:
                transcript(text, keys, data, issues, number)
        unassigned = [f"json[{p['line']},{p['column']}]" for p in issues if "task_id" not in p]
        if unassigned:
            for key in keys - data.keys():
                data[key] = ReplyError("missing", *unassigned[:20])
        return data
    if args.exchange:
        scratch = external(args.exchange, folder, roots)
        require(scratch.is_dir(), "交接目录不存在")
        names = {k + ext for k in keys for ext in (".task.json", ".json", ".time.json")}
        require(all(p.name in names for p in scratch.iterdir()), "交接目录包含其他批次或未知文件")
        load_timings(scratch, batch, folder, roots, timings)
        files = [(k, scratch / (k + ".json")) for k in sorted(keys)]
        files = [(k, p) for k, p in files if p.exists() or p.is_symlink()]
    elif args.reply_file:
        files = args.reply_file
    else:
        raw = sys.stdin.buffer.read(MAX_BYTES + 1)
        require(len(raw) <= MAX_BYTES, "回包过大")
        try:
            return decode(raw.decode("utf-8-sig"))
        except json.JSONDecodeError as e:
            raise ValueError(f"外层 JSON 第 {e.lineno} 行、第 {e.colno} 列格式错误，请使用英文双引号") from None
        except (UnicodeError, RecursionError):
            raise ValueError("外层 JSON 必须是有效 UTF-8 且嵌套层数有限") from None
    remaining, data = MAX_BYTES, {}
    for key, path in files:
        require(key in keys and key not in data, "过期或重复的回包文件")
        raw = read_external(path, folder, roots, remaining)
        remaining -= len(raw)
        try:
            data[key] = raw.decode("utf-8-sig")
        except UnicodeError:
            data[key] = None  # isolate a damaged file from valid siblings
    return data
