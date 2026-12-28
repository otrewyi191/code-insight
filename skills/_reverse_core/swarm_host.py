"""Import a host's explicit batch export of final answers, never a session or tool history."""
import json

from swarm_metrics import validate_timings
from swarm_protocol import ReplyError, decode, require
from swarm_transcript import transcript


def records(text):
    try:
        value = decode(text)
    except json.JSONDecodeError:
        # A JSONL envelope must itself be intact. Damage inside result strings is isolated later.
        try:
            value = [decode(line) for line in text.split("\n") if line.strip()]
        except json.JSONDecodeError:
            raise ValueError("宿主导出须为 JSON 数组、单个结果或逐行完整的 JSONL 记录") from None
    return value if type(value) is list else [value]


def unpack(record):
    if type(record) is str:
        return {}, record
    require(type(record) is dict, "宿主导出仅接收最终回答")
    if "repo" in record or "items" in record or "findings" in record:
        return {}, record  # Worker fields can never supply a host measurement.
    require(record.get("role", "assistant") == "assistant" and
            record.get("type", "result") in ("assistant", "result") and
            set(record).intersection(("content", "result")) in ({"content"}, {"result"}),
            "请只导出本批最终回答，不接收对话或工具日志")
    answer = record.get("result", record.get("content"))
    if type(answer) is list:
        require(len(answer) == 1 and type(answer[0]) is dict and answer[0].get("type") == "text"
                and type(answer[0].get("text")) is str, "仅接收单个最终 text 块")
        answer = answer[0]["text"]
    require(answer is None or type(answer) in (dict, str), "宿主回答必须是原文、对象或 null")
    return record, answer


def observation(record):
    fields = {k:record[k] for k in ("start_ms", "end_ms", "elapsed_ms", "duration_ms") if k in record}
    if not fields:
        return
    if set(fields) == {"duration_ms"}:
        fields = dict(elapsed_ms=fields["duration_ms"])
    if set(fields) == {"start_ms", "end_ms"}:
        require(all(type(v) is int for v in fields.values()), "任务时间窗须为整数毫秒")
        fields["elapsed_ms"] = fields["end_ms"] - fields["start_ms"]
    return fields


def import_results(text, batch, data, issues, timings, offset=0):
    tasks = {t["task_id"]:t for t in batch}
    rows = records(text)
    require(0 < len(rows) <= len(tasks)-offset, "宿主最终回答数与当前批次不符")
    for number, row in enumerate(rows, offset+1):
        meta, raw = unpack(row)
        key = meta.get("task_id")
        found, faults = {}, []
        if type(raw) is dict:
            require(type(raw.get("task_id")) is str, "回包缺少任务编号")
            found[raw["task_id"]] = raw
        elif raw and "{" in raw:
            transcript(raw, tasks.keys(), found, faults, number)
            require(len(faults) + sum(not isinstance(v, ReplyError) for v in found.values()) == 1,
                    "每个宿主结果只允许一个回答")
        if key is None and found:
            key = next(iter(found))
        require(type(key) is str and key in tasks and key not in data and (not found or key in found),
                "宿主结果缺少可核对的任务编号、编号不一致、跨批或重复")
        if "attempt" in meta:
            require(type(meta["attempt"]) is int and meta["attempt"] == tasks[key]["attempt"],
                    "宿主记录不是当前尝试")
        timing = observation(meta)
        if timing is not None:
            require(key not in timings, "计时重复，请保留一种实测来源")
            validate_timings({key:timing}, {key}, 1, set())
            timings[key] = timing
        if faults:
            problem, = faults
            issues.append(dict(problem, task_id=key))
            data[key] = ReplyError("format", f"json[{problem['line']},{problem['column']}]")
        elif not found:
            data[key] = ReplyError("format", "reply") if raw and raw.strip() else ReplyError("missing")
        else:
            data[key] = found[key]
    return offset + len(rows)
