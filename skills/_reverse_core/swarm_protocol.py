"""Pure review protocol. Only the host can dispatch agents. No filesystem side effects."""
from collections import Counter, defaultdict
import json
import re
from snapshot import digest
from swarm_plan import SCHEMA


class InvalidReference(ValueError):
    """A foreign or forged reference is terminal, not a transient tool failure."""


def bound(condition):
    if not condition:
        raise InvalidReference("任务身份、范围或证据不一致")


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


def validate_result(task, reply, catalog):
    require(type(reply) is dict)
    require(set(IDENTITY) <= reply.keys() and type(reply["attempt"]) is int)
    bound(all(reply[k] == task[k] for k in IDENTITY))
    require(set(reply) <= set(IDENTITY) | {"status", "reviewed_paths", "findings", "unknowns", "coverage"})
    require(reply.get("status") in ("ok", "partial", "blocked"))
    for key in ("reviewed_paths", "findings", "unknowns"):
        require(type(reply.get(key)) is list and len(reply[key]) <= 500)
    require(type(reply.get("coverage", [])) is list)
    allowed = {key: catalog[key] for key in task["evidence_ids"]}
    paths = {r["path"] for rows in allowed.values() for r in rows}
    for path in reply["reviewed_paths"]:
        bound(type(path) is str and path in paths)
    for note in reply["unknowns"]:
        safe_text(note)
    require(reply["status"] == "ok" or reply["unknowns"], "未完成须说明原因")

    def evidence(rows):
        require(type(rows) is list and 0 < len(rows) <= 500)
        for row in rows:
            require(type(row) is dict and row.get("role") in ("support", "counter"))
            ref = {k: v for k, v in row.items() if k != "role"}
            require(type(ref.get("id")) is str and ref.get("path") in reply["reviewed_paths"])
            bound(any(digest(ref) == digest(x) for x in allowed.get(ref["id"], [])))
        return distinct(rows)

    result = dict(reply, reviewed_paths=sorted(set(reply["reviewed_paths"])),
                  unknowns=sorted(set(reply["unknowns"])))
    if "coverage" in reply:
        result["coverage"] = evidence(reply["coverage"])
    findings = []
    for item in reply["findings"]:
        require(type(item) is dict and set(item) in ({"claim", "limits", "evidence"},
                                                     {"claim", "limits", "evidence", "topic", "stance"}))
        safe_text(item["claim"])
        safe_text(item["limits"])
        if "topic" in item:
            safe_text(item["topic"])
            require(item["stance"] in ("yes", "no", "unknown"))
        findings.append(dict(item, evidence=evidence(item["evidence"])))
    require(findings or result.get("coverage") or reply["status"] == "blocked", "无发现时须提供覆盖证据")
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
        self.tasks = {t["task_id"]: t for t in plan["tasks"]}
        self.width = plan["width"]
        self.results = {}
        self.attempts = Counter()
        self.rounds = []
        self.failed = {}
        self.conflicts = {}

    def ready(self):
        left = set(self.tasks) - self.results.keys() - self.failed.keys()
        completed = {k for k, r in self.results.items() if r["status"] != "blocked"}
        available = [k for k in sorted(left) if set(self.tasks[k]["depends"]) <= completed]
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
        require(set(event) == {"batch", "limited", "sent", "elapsed_ms", "tokens", "results", "errors"})
        for field in ("elapsed_ms", "tokens"):
            n = event[field]
            require(n == "unknown" or (type(n) is int and n >= 0))
        keys = {t["task_id"] for t in batch}
        sent, errors, replies = event["sent"], event["errors"], event["results"]
        require(type(sent) is int and 0 <= sent <= len(keys), "派发数无效")
        require(type(errors) is dict and type(replies) is dict)
        require(keys == errors.keys() | replies.keys() and not errors.keys() & replies.keys())
        if self.plan["selected"] == "swarm" and self.width > 1:
            require(sent >= len(replies), "须按宿主实际派发数登记")
        else:
            require(sent == 0, "串行模式禁止派发")
        for t in batch:
            key = t["task_id"]
            self.attempts[key] += 1
            if key in errors:
                require(errors[key] in ("missing", "format", "tool", "invalid_reference"))
                if t["attempt"] == 2 or errors[key] == "invalid_reference":
                    self.failed[key] = errors[key]
            else:
                result = validate_result(t, replies[key], self.catalogs[t["repo"]])
                require(result == replies[key], "回包未规范化")
                self.results[key] = result
        self.rounds.append(event)
        if event["limited"]:
            self.width = max(1, self.width-1)

    def receive(self, payload, **metadata):
        batch = self.ready()
        require(type(payload) is dict and payload.keys() <= {t["task_id"] for t in batch}, "过期或额外的回包")
        event = dict(metadata, results={}, errors={})
        for t in batch:
            key = t["task_id"]
            if key not in payload:
                event["errors"][key] = "missing"
                continue
            raw = payload[key]
            if raw == {"error": "tool"}:
                event["errors"][key] = "tool"
                continue
            try:
                reply = decode(raw) if isinstance(raw, str) else raw
                event["results"][key] = validate_result(t, reply, self.catalogs[t["repo"]])
            except InvalidReference:
                event["errors"][key] = "invalid_reference"
            except (ValueError, KeyError, TypeError):
                # Never write unverified text, even into a diagnostic.
                event["errors"][key] = "format"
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
                       batches=[{k: v for k, v in e.items() if k not in ("results", "errors")} for e in self.rounds])
        for key in ("tokens", "elapsed_ms"):
            values = [e[key] for e in self.rounds]
            summary[key] = sum(values) if values and "unknown" not in values else "unknown"
        unknowns = {k: r["unknowns"] for k, r in self.results.items() if r["unknowns"]}
        return dict(schema=SCHEMA, summary=summary, findings=findings, uncovered=missing, unknowns=unknowns,
                    conflicts=self.conflicts, execution_allowed=False)


def decode(text):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), "JSON 字段重复")
        return obj
    return json.loads(text, object_pairs_hook=unique)
