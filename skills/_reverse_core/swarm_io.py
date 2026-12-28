"""Local host exchange. Workers retain read-only privileges."""
import json
import os
from pathlib import Path
import sys
import time

from snapshot import digest
from swarm_protocol import decode, decoder, require

MAX_BYTES = 8 * 1024 * 1024


def write_new(path, data):
    with path.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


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
    return (f"只读复核。用 Read 读取 {path} 和其中 read_once 的规范，不写文件、不派发、不执行工程。"
            + packet["reply_rules"])


def export_batch(scratch, packets):
    """Export complete packets, without pagination, to a fresh host-private directory."""
    scratch.mkdir(mode=0o700)
    tasks = []
    for packet in packets:
        key = packet["task_id"]
        path = scratch / (key + ".task.json")
        write_new(path, packet)
        tasks.append(dict(task_id=key, attempt=packet["attempt"], packet=str(path),
                          dispatch_prompt=dispatch(packet, path),
                          reply=str(scratch / (key + ".json"))))
    return tasks


def read_external(path, folder, roots, remaining):
    path = external(Path(path), folder, roots)
    require(path.is_file() and path.stat().st_nlink == 1, "回包必须是独立普通文件")
    with path.open("rb") as stream:
        raw = stream.read(remaining + 1)
    require(len(raw) <= remaining, "回包过大")
    return raw


def transcript(text, keys, data):
    """Extract whole JSON replies. Reject ambiguous envelopes before touching the ledger."""
    parser = decoder()
    offset = 0
    count = 0
    while True:
        start = text.find("{", offset)
        if start < 0:
            break
        try:
            obj, offset = parser.raw_decode(text, start)
        except json.JSONDecodeError as e:
            raise ValueError(f"原始回答第 {e.lineno} 行、第 {e.colno} 列 JSON 无效，未提交本批") from None
        except (UnicodeError, RecursionError):
            raise ValueError("原始回答编码或嵌套无效") from None
        key = obj.get("task_id")
        require(type(key) is str and key in keys, "原始回答包含无任务编号或非本批 JSON，未提交本批")
        require(key not in data, "原始回答中同一任务重复，未提交本批")
        data[key] = obj
        count += 1
    require(count, "原始回答没有完整 JSON 对象，未提交本批")


def payload(args, batch, folder, roots):
    keys = {t["task_id"] for t in batch}
    if args.transcript:
        remaining, data = MAX_BYTES, {}
        require(args.transcript.count("-") <= 1, "标准输入只能读取一次")
        for path in args.transcript:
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
            transcript(text, keys, data)
        return data
    if args.exchange:
        scratch = external(args.exchange, folder, roots)
        require(scratch.is_dir(), "交接目录不存在")
        names = {k + ext for k in keys for ext in (".task.json", ".json")}
        require(all(p.name in names for p in scratch.iterdir()), "交接目录包含其他批次或未知文件")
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
