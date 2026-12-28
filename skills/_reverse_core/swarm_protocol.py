"""Pure review protocol. Only the host can dispatch agents. No filesystem side effects."""
from collections import Counter, defaultdict
import json
import re
from snapshot import digest
from swarm_compact import flat_rows, reply_at
from swarm_plan import SCHEMA
from swarm_metrics import enrich, validate_timings


class ReplyError(ValueError):
    """Only emit protocol field names and fixed codes, never untrusted reply values."""
    def __init__(self, code, *fields):
        self.code = code
        self.fields = list(fields)
        super().__init__(code + " " + ", ".join(fields))


def ref_key(ref):
    return digest(ref)[:16]


def reference_index(task, catalog):
    index = {}
    for eid in task["evidence_ids"]:
        for ref in catalog[eid]:
            key = ref_key(ref)
            require(key not in index or index[key] == ref, "证据简码冲突")
            index[key] = ref
    return index


DFX_ID = re.compile(r"R-[0-9a-f]{10}-E[X]?-([0-9a-f]{12})")


def reference_names(index, catalog):
    """Resolve exact inventory IDs or unambiguous DFx tails, never fuzzy matches."""
    names = dict(index)
    tails = Counter()
    for eid in catalog:
        match = DFX_ID.fullmatch(eid)
        if match:
            tails[match[1]] += 1
    for ref in index.values():
        eid = ref["id"]
        if eid in names and names[eid] != ref:
            names[eid] = None
        else:
            names[eid] = ref
        match = DFX_ID.fullmatch(eid)
        if match and tails[match[1]] == 1 and match[1] not in catalog:
            names[match[1]] = names[eid]
    return names


def display_ref(row, names):
    """Prefer the inventory ID. A history ID with several anchors needs the exact digest."""
    eid = row["id"]
    match = DFX_ID.fullmatch(eid)
    if match and names.get(match[1]) == row:
        return match[1]
    if names.get(eid) == row:
        return eid
    return ref_key(row)


def require(condition, message="回传格式错误"):
    if not condition:
        raise ValueError(message)


def distinct(items):
    return [v for _, v in sorted({digest(v): v for v in items}.items())]


def safe_text(text):
    require(type(text) is str and 0 < len(text.strip()) <= 1200)
    require(not re.search(r"[\x00-\x1f]|(?:https?|jdbc|sftp)://|(?:password|token|secret|api[_-]?key)\s*[=:]"
                          r"|private[_-](?:test|dummy)|do_not_print|[\w.+-]+@[\w.-]+\.\w+|[A-Za-z]:[\\/]", text, re.I),
            "回复含疑似敏感信息，请脱敏")


IDENTITY = ("repo", "run_id", "task_id", "scope_id", "attempt")


# Diagnostics persisted in a batch contain only protocol locations, never source or answer text.
FIELD = re.compile(
    r"repo|run_id|task_id|scope_id|attempt|reply|status|reviewed_paths|findings|unknowns|coverage"
    r"|items(?:\[\d{1,3}\](?:\[[0-3]\](?:\[\d{1,3}\])?)?)?"
    r"|topics(?:\[\d{1,3}\](?:\.(?:topic|stance))?)?|coverage\[\d{1,3}\]"
    r"|json\[\d{1,8},\d{1,8}\]|(?:reviewed_paths|unknowns)\[\d{1,3}\]"
    r"|findings\[\d{1,3}\](?:\.(?:claim|limits|topic|stance|evidence))?"
    r"|(?:findings\[\d{1,3}\]\.evidence|coverage)\[\d{1,3}\]\.(?:ref|role|id|line|side|version|path|module|symbol)"
)


BRACKETS = "每个条目需要用 [ ] 包起来，条目之间用逗号分隔。外层 items 也要保留 [ ]。"
REPAIR_NOTE = "已自动修正 items 的条目括号，按每四个元素一组核验。"


def correction_hint(code, fields):
    """Generate actionable advice only from validated codes and protocol locations."""
    if not fields:
        return {"missing":"上次没有收到可归属的回包，请把 task_id 放在开头，返回完整合法 JSON。",
                "tool":"上次工具调用失败，请重新核对本次任务包并返回完整 JSON。"}.get(code,"请按本次任务包重新回传。")
    field = fields[0]
    loc = re.fullmatch(r"json\[(\d+),(\d+)\]",field)
    if loc:
        if code == "missing":
            return (f"上次未收到可归属的回答。批内有无法归属的 JSON 错误（第 {loc[1]} 行、第 {loc[2]} 列），"
                    "请先写 task_id 并确认 JSON 合法。" + BRACKETS)
        return f"上次的回答不是合法 JSON，错误在第 {loc[1]} 行、第 {loc[2]} 列。检查英文双引号、逗号和括号配对。" + BRACKETS
    if code == "invalid_reference":
        return "任务身份不匹配，拒绝使用其他仓库、范围或尝试的回答。"
    if code == "reference":
        return f"{field} 超出范围或与锚点不符。只复制本任务对应版本的 evidence.ref，路径限 allowed_paths。"
    if field.startswith("topics"):
        return f"{field} 应指向现有的 items 序号，给出非空 topic 和 stance（yes、no 或 unknown）。"
    if re.fullmatch(r"items\[\d+\]\[[23]\]",field):
        if len(fields) > 1:
            return f"{field} 支持和反证数组合计须有 1 到 500 个真实编号。"
        return f"{field} 必须是编号数组，单个编号也要加方括号，无反证用 []。"
    if field == "items" or re.fullmatch(r"items\[\d+\]",field):
        return f"{field} 每项固定 4 个元素，一项只写一个判断。命题和立场移至顶层 topics。" + BRACKETS
    if field == "findings":
        return "请使用完整 reply_template，findings 必须为数组，不使用 items。"
    if field in IDENTITY:
        return "缺少身份字段 " + "、".join(fields) + "。请原样复制本次模板。"
    return f"{field} 格式不符，请对照模板，使用非空且已脱敏的短句和合法 JSON。"


def expand_compact(reply, schema=SCHEMA):
    """Compact senders attest to reading the cited paths. All normal checks still apply."""
    if set(reply) - set(IDENTITY) - {"status", "items", "coverage", "unknowns", "topics"}:
        raise ReplyError("format", "reply")
    items = reply["items"]
    if type(items) is not list or len(items) > 500:
        raise ReplyError("format", "items")
    topics = reply.get("topics", {})
    if type(topics) is not dict or not topics.keys() <= {str(i) for i in range(len(items))}:
        raise ReplyError("format", "topics")

    def refs(values, role, field):
        if type(values) is not list or len(values) > 500:
            raise ReplyError("format", field)
        return [dict(ref=v, role=role) for v in values]

    out = {k:v for k,v in reply.items() if k not in ("items", "topics")}
    out.update(reviewed_paths=[], findings=[])
    if "coverage" in reply:
        out["coverage"] = refs(reply["coverage"], "support", "coverage")
    for i, item in enumerate(items):
        field = f"items[{i}]"
        lengths = (4,) if schema in ("1.3", SCHEMA) or "topics" in reply else (3, 4, 6)
        if type(item) is not list or len(item) not in lengths:
            raise ReplyError("format", field)
        proof = refs(item[2], "support", field + "[2]")
        if len(item) >= 4:
            proof += refs(item[3], "counter", field + "[3]")
        if not 0 < len(proof) <= 500:
            raise ReplyError("format", field + "[2]", field + "[3]")
        finding = dict(claim=item[0], limits=item[1], evidence=proof)
        if str(i) in topics:
            note = topics[str(i)]
            if type(note) is not dict or set(note) != {"topic", "stance"}:
                raise ReplyError("format", f"topics[{i}]")
            finding.update(note)
        elif len(item) == 6:
            finding.update(topic=item[4], stance=item[5])
        out["findings"].append(finding)
    return out


def validate_result(task, reply, catalog, schema=SCHEMA, repairs=None):
    if type(reply) is not dict:
        raise ReplyError("format", "reply")
    wrong = [k for k in IDENTITY if k in reply and
             (type(reply[k]) is not type(task[k]) or reply[k] != task[k])]
    if wrong:
        raise ReplyError("invalid_reference", *wrong)
    missing = [k for k in IDENTITY if k not in reply]
    if missing:
        raise ReplyError("format", *missing)
    compact = "items" in reply
    if schema == SCHEMA and task["attempt"] == 3 and compact:
        raise ReplyError("format", "findings")
    if compact:
        rows = flat_rows(reply["items"]) if schema == SCHEMA else None
        if rows is not None:
            reply = dict(reply, items=rows)
        items = reply["items"]
        reply = expand_compact(reply, schema)
    if set(reply) - set(IDENTITY) - {"status", "reviewed_paths", "findings", "unknowns", "coverage"}:
        raise ReplyError("format", "reply")
    if reply.get("status") not in ("ok", "partial", "blocked"):
        raise ReplyError("format", "status")
    for key in ("reviewed_paths", "findings", "unknowns"):
        if type(reply.get(key)) is not list or len(reply[key]) > 500:
            raise ReplyError("format", key)
    index = reference_index(task, catalog)
    names = reference_names(index, catalog)
    paths = {r["path"] for r in index.values()}
    cited_paths = set()
    faults = []

    def fault(field):
        if len(faults) < 20:
            faults.append(field)

    def text(value, field):
        try:
            safe_text(value)
            value.encode("utf8")
        except ValueError:
            raise ReplyError("format", field) from None

    for i, path in enumerate(reply["reviewed_paths"]):
        if type(path) is not str or path not in paths:
            fault(f"reviewed_paths[{i}]")
    for i, note in enumerate(reply["unknowns"]):
        text(note, f"unknowns[{i}]")
    if reply["status"] != "ok" and not reply["unknowns"]:
        raise ReplyError("format", "unknowns")

    def evidence(rows, field, index=None):
        if type(rows) is not list or not 0 < len(rows) <= 500:
            raise ReplyError("format", field)
        expanded = []
        for i, row in enumerate(rows):
            where = f"{field}[{i}]"
            if compact and index is not None:
                n = len(items[index][2])
                where = f"items[{index}][2][{i}]" if i < n else f"items[{index}][3][{i-n}]"
            if type(row) is not dict or row.get("role") not in ("support", "counter"):
                raise ReplyError("format", where + ".role")
            if set(row) == {"id", "role"}:
                row = dict(ref=row["id"], role=row["role"])
            if "ref" in row and (type(row["ref"]) is not str or not names.get(row["ref"])):
                fault(where if compact else where + ".ref")
                continue
            if set(row) == {"ref", "role"}:
                ref = names[row["ref"]]
            else:
                ref = {k: v for k, v in row.items() if k not in ("role", "ref")}
                eid = ref.get("id")
                if type(eid) is not str or eid not in task["evidence_ids"]:
                    fault(where + ".id")
                    continue
                # One history ID can have multiple anchors on either side. Never splice them.
                candidates = [names[row["ref"]]] if "ref" in row else catalog[eid]
                if not any(digest(ref) == digest(r) for r in candidates):
                    def mismatches(r):
                        return [k for k in r if k not in ref or digest(r[k]) != digest(ref[k])]
                    fields = min((mismatches(r) for r in candidates), key=len)
                    for name in fields or ["ref"]:
                        fault(where + "." + name)
                    continue
            if compact:
                cited_paths.add(ref["path"])
                if len(cited_paths) > 500:
                    raise ReplyError("format", "reviewed_paths")
            elif ref["path"] not in reply["reviewed_paths"]:
                fault(where + ".path")
                continue
            expanded.append(dict(ref, role=row["role"]))
        return distinct(expanded)

    result = dict(reply, unknowns=sorted(set(reply["unknowns"])))
    if "coverage" in reply:
        result["coverage"] = evidence(reply["coverage"], "coverage")
    findings = []
    for i, item in enumerate(reply["findings"]):
        field = f"findings[{i}]"
        if type(item) is not dict or set(item) not in ({"claim", "limits", "evidence"},
                                                      {"claim", "limits", "evidence", "topic", "stance"}):
            raise ReplyError("format", field)
        text(item["claim"], f"items[{i}][0]" if compact else field + ".claim")
        text(item["limits"], f"items[{i}][1]" if compact else field + ".limits")
        if "topic" in item:
            topic = f"topics[{i}]" if compact else field
            text(item["topic"], topic + ".topic")
            if item["stance"] not in ("yes", "no", "unknown"):
                raise ReplyError("format", topic + ".stance")
        findings.append(dict(item, evidence=evidence(item["evidence"], field + ".evidence", i)))
    if faults:
        raise ReplyError("reference", *faults)
    result["reviewed_paths"] = sorted(cited_paths if compact else set(reply["reviewed_paths"]))
    if not (findings or result.get("coverage") or reply["status"] == "blocked"):
        raise ReplyError("format", "coverage")
    if compact and rows is not None and repairs is not None:
        repairs[task["task_id"]] = "items_brackets"
    result["findings"] = distinct(findings)
    return result


def disputes(tasks, results):
    """Bundle opposing statements as one neutral counter-review per repository."""
    sides = defaultdict(lambda: defaultdict(list))
    for t in tasks:
        for f in results.get(t["task_id"], {}).get("findings", []):
            if "topic" in f and f["stance"] != "unknown":
                sides[t["repo"], f["topic"]][f["stance"]].extend(f["evidence"])
    grouped = defaultdict(list)
    for (repo, topic), entries in sorted(sides.items()):
        if len(entries) == 2:
            ids = sorted({r["id"] for rows in entries.values() for r in rows})
            grouped[repo].append(dict(topic=topic, evidence_ids=ids))
    return dict(grouped)


class Review:
    def __init__(self, plan, catalogs):
        self.plan, self.catalogs = plan, catalogs
        self.schema = plan.get("schema", SCHEMA)
        self.diagnostics = {}
        self.tasks = {t["task_id"]: t for t in plan["tasks"]}
        self.width = plan["width"]
        self.results = {}
        self.attempts = Counter()
        self.rounds = []
        self.failed = {}
        self.conflicts = {}

    def incomplete(self, task):
        if self.schema != SCHEMA or task["module"] != "advise":
            return {}
        status = {k: self.failed.get(k) or self.results[k]["status"] for k in task["depends"]}
        return {k:v for k,v in status.items() if v != "ok"}

    def limit_coverage(self, task, result):
        if self.incomplete(task) and result["status"] == "ok":
            notes = result["unknowns"]
            if len(notes) < 500:
                notes = sorted(set(notes + ["上游复核未完全覆盖，详见 incomplete_dependencies。"]))
            return dict(result, status="partial", unknowns=notes)
        return result

    def rescue_formats(self):
        """Only a synthesis with no usable input can unlock a final full-format attempt."""
        available = {k for k,r in self.results.items() if r["status"] != "blocked"}
        terminal = self.results.keys() | self.failed.keys()
        frozen = {d for k,t in self.tasks.items() if self.attempts[k] for d in t["depends"]}
        for t in self.tasks.values():
            deps = set(t["depends"])
            if t["module"] != "advise" or not deps <= terminal or deps & available:
                continue
            for key in deps - frozen:
                if self.failed.get(key) == "format" and self.attempts[key] == 2:
                    codes = [e["errors"][key] for e in self.rounds if key in e["errors"]]
                    if codes == ["format", "format"]:
                        del self.failed[key]

    def ready(self):
        left = set(self.tasks) - self.results.keys() - self.failed.keys()
        completed = {k for k, r in self.results.items() if r["status"] != "blocked"}
        terminal = self.results.keys() | self.failed.keys()
        available = []
        for key in sorted(left):
            task = self.tasks[key]
            deps = set(task["depends"])
            # Only advisory synthesis may use partial inputs, and only after retries conclude.
            if deps <= completed or (self.schema == SCHEMA and task["module"] == "advise"
                                     and deps <= terminal and deps & completed):
                available.append(key)
        if not available and not self.conflicts:
            self.conflicts = disputes(self.plan["tasks"], self.results)
            for repo, issues in self.conflicts.items():
                parent = next(t for t in self.plan["tasks"] if t["repo"] == repo)
                key = repo + "-counter"
                self.tasks[key] = dict(parent, task_id=key, module="counter",
                                       question="独立回读证据，分别寻找能推翻两种解释的材料，明确未决边界。",
                                       subjects=[i["topic"] for i in issues], scope_id=digest(issues)[:16],
                                       evidence_ids=sorted({e for i in issues for e in i["evidence_ids"]}),
                                       rules=[], depends=[])
                available.append(key)
        queue = []
        for key in available[:self.width]:
            queue.append(dict(self.tasks[key], attempt=self.attempts[key]+1))
        return queue

    def apply(self, event):
        batch = self.ready()
        require(batch and event["batch"] == len(self.rounds)+1, "拒绝过期或重复批次")
        require(type(event["batch"]) is int and type(event["limited"]) is bool)
        fields = {"batch", "limited", "sent", "elapsed_ms", "tokens", "results", "errors"}
        if self.schema != "1.0":
            fields.update(("diagnostics", "elapsed_source"))
            source = event["elapsed_source"]
            require(source in ("host", "next_to_submit", "unknown"))
            require((source == "unknown") == (event["elapsed_ms"] == "unknown"))
            details = event["diagnostics"]
            require(type(event["errors"]) is dict and type(details) is dict and details.keys() == event["errors"].keys())
            for names in details.values():
                require(type(names) is list and len(names) <= 20)
                require(all(type(f) is str and FIELD.fullmatch(f) for f in names))
        if self.schema in ("1.2", "1.3", SCHEMA):
            fields.add("task_timings")
        if self.schema == SCHEMA:
            fields.add("repairs")
        require(set(event) == fields)
        for field in ("elapsed_ms", "tokens"):
            n = event[field]
            require(n == "unknown" or (type(n) is int and n >= 0))
        keys = {t["task_id"] for t in batch}
        sent, errors, replies = event["sent"], event["errors"], event["results"]
        require(type(sent) is int and 0 <= sent <= len(keys), "派发数无效")
        require(type(errors) is dict and type(replies) is dict)
        require(keys == errors.keys() | replies.keys() and not errors.keys() & replies.keys())
        if self.schema == SCHEMA:
            fixes = event["repairs"]
            require(type(fixes) is dict and fixes.keys() <= replies.keys())
            require(all(code == "items_brackets" and type(replies[k]) is dict and replies[k].get("findings")
                        for k,code in fixes.items()))
        if self.schema in ("1.2", "1.3", SCHEMA):
            validate_timings(event["task_timings"], keys, sent, replies.keys() if sent else set())
        if self.plan["selected"] == "swarm" and self.width > 1:
            require(sent >= len(replies), "须按宿主实际派发数登记")
        else:
            require(sent == 0, "串行模式禁止派发")
        for t in batch:
            key = t["task_id"]
            self.attempts[key] += 1
            if key in errors:
                require(errors[key] in ("missing", "format", "tool", "invalid_reference") or
                        (self.schema != "1.0" and errors[key] == "reference"))
                self.diagnostics[key] = dict(error=errors[key], fields=event.get("diagnostics", {}).get(key, []))
                if t["attempt"] >= 2 or errors[key] == "invalid_reference":
                    self.failed[key] = errors[key]
            else:
                result = validate_result(t, replies[key], self.catalogs[t["repo"]], self.schema)
                require(self.limit_coverage(t, result) == replies[key], "回包未规范化或未标明上游缺口")
                self.results[key] = result
        self.rounds.append(event)
        if self.schema == SCHEMA and self.failed:
            self.rescue_formats()
        if event["limited"]:
            self.width = max(1, self.width-1)

    def inspect(self, payload):
        batch = self.ready()
        require(batch and type(payload) is dict and payload.keys() <= {t["task_id"] for t in batch},
                "无就绪任务、过期或额外的回包")
        results, errors, diagnostics, repairs = {}, {}, {}, {}
        for t in batch:
            key = t["task_id"]
            raw = payload.get(key)
            try:
                if key not in payload:
                    raise ReplyError("missing")
                if raw == {"error": "tool"}:
                    raise ReplyError("tool")
                if isinstance(raw, ReplyError):
                    raise raw
                reply = decode_reply(raw) if isinstance(raw, str) else raw
                result = validate_result(t, reply, self.catalogs[t["repo"]], self.schema, repairs)
                results[key] = self.limit_coverage(t, result)
            except ReplyError as e:
                errors[key] = ("invalid_reference" if self.schema == "1.0" and e.code == "reference" else e.code)
                diagnostics[key] = e.fields
            except json.JSONDecodeError as e:
                errors[key] = "format"
                diagnostics[key] = [f"json[{e.lineno},{e.colno}]"]
            except (ValueError, KeyError, TypeError, RecursionError):
                errors[key] = "format"
                diagnostics[key] = ["reply"]
        event = dict(results=results, errors=errors, diagnostics=diagnostics)
        if self.schema == SCHEMA:
            event["repairs"] = repairs
        return event

    def receive(self, payload, **metadata):
        event = dict(metadata, **self.inspect(payload))
        if self.schema in ("1.2", "1.3", SCHEMA):
            event.setdefault("task_timings", {})
        else:
            require(not event.pop("task_timings", None), "旧协议不支持单任务计时，请使用 2.3.0 重新取证")
        if self.schema != "1.0":
            event.setdefault("elapsed_source", "unknown" if event["elapsed_ms"] == "unknown" else "host")
        else:
            event.pop("diagnostics")
            event.pop("elapsed_source", None)
        self.apply(event)
        return event

    def merge(self):
        require(not self.ready(), "仍有待处理任务，请先收齐本批结果")
        statuses = Counter(r["status"] for r in self.results.values())
        missing = [{"task_id": k, "subjects": t["subjects"], "reason": self.failed.get(k, "dependency")}
                   for k, t in sorted(self.tasks.items()) if k not in self.results]
        for k, r in sorted(self.results.items()):
            if r["status"] != "ok":
                missing.append(dict(task_id=k, subjects=self.tasks[k]["subjects"], reason=r["unknowns"]))
        indexed = defaultdict(list)
        for k, r in sorted(self.results.items()):
            for f in r["findings"]:
                indexed[(r["repo"], f["claim"], f["limits"], f.get("topic", ""), f.get("stance", ""))].append((k, f))
        findings = []
        for (repo, claim, limits, topic, stance), items in sorted(indexed.items()):
            findings.append(dict(repo=repo, claim=claim, limits=limits, topic=topic, stance=stance,
                                 evidence=distinct([e for _, f in items for e in f["evidence"]]),
                                 tasks=sorted({k for k, _ in items})))
        sent = sum(e["sent"] for e in self.rounds)
        summary = dict(requested=self.plan["options"]["strategy"], selected=self.plan["selected"],
                       actual="swarm" if sent else ("serial" if self.results else "static"),
                       planned=len(self.plan["tasks"]), dispatched=sent, counter_reviews=len(self.conflicts),
                       ok=statuses["ok"], partial=statuses["partial"], blocked=statuses["blocked"],
                       retries=sum(n-1 for n in self.attempts.values()), measured_concurrency="unknown",
                       batches=[{k: v for k, v in e.items() if k not in ("results", "errors", "diagnostics")} for e in self.rounds])
        for key in ("tokens", "elapsed_ms"):
            values = [e[key] for e in self.rounds]
            summary[key] = sum(values) if values and "unknown" not in values else "unknown"
        if self.schema != "1.0":
            summary.update(accepted=len(self.results), failed=len(self.failed),
                           dependency_blocked=sum(m["reason"] == "dependency" for m in missing),
                           rejections=dict(Counter(code for e in self.rounds for code in e["errors"].values())))
            for batch, event in zip(summary["batches"], self.rounds):
                batch.update(accepted=len(event["results"]), rejected=len(event["errors"]))
            for item in missing:
                if item["reason"] == "dependency":
                    item["blocked_by"] = [k for k in self.tasks[item["task_id"]]["depends"]
                                          if self.results.get(k, {}).get("status", "blocked") == "blocked"]
        if self.schema in ("1.2", "1.3", SCHEMA):
            enrich(summary, partial=self.schema in ("1.3", SCHEMA))
        if self.schema == SCHEMA:
            summary["repaired"] = sum(len(e["repairs"]) for e in self.rounds)
            for item in missing:
                key = item["task_id"]
                if key in self.results and (gaps := self.incomplete(self.tasks[key])):
                    item["incomplete_dependencies"] = gaps
            summary["dependency_partial"] = sum("incomplete_dependencies" in m and
                                                self.results[m["task_id"]]["status"] == "partial" for m in missing)
            summary["full_format_retries"] = sum(n == 3 for n in self.attempts.values())
            rejected_ms = []
            missing_times = 0
            for batch, event in zip(summary["batches"], self.rounds):
                timings = event["task_timings"]
                keys = timings.keys() & event["errors"].keys()
                batch["timed_rejections"] = sorted(keys)
                rejected_ms.extend(timings[k]["elapsed_ms"] for k in keys)
                if event["sent"]:
                    missing_times += event["sent"] - len(event["results"]) - len(keys)
            summary["rejected_duration_ms"] = dict(count=len(rejected_ms), missing=missing_times,
                                                   total=sum(rejected_ms) if rejected_ms else "unknown")
        unknowns = {k: r["unknowns"] for k, r in self.results.items() if r["unknowns"]}
        return dict(schema=self.schema, summary=summary, findings=findings, uncovered=missing, unknowns=unknowns,
                    conflicts=self.conflicts, execution_allowed=False)


def decoder():
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "JSON 字段重复")
        return obj
    return json.JSONDecoder(object_pairs_hook=unique)


def decode_reply(text):
    stripped = text.strip(" \t\r\n")
    if not stripped.startswith("{"):
        return decode(text)
    start = len(text) - len(text.lstrip(" \t\r\n"))
    obj, end = reply_at(text, start, decoder())
    if text[end:].strip(" \t\r\n"):
        raise json.JSONDecodeError("Extra data", text, end)
    return obj


def decode(text):
    return decoder().decode(text)
