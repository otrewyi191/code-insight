"""Derive review work solely from the artifacts of this run. No model or target execution."""
from collections import defaultdict
import json
from pathlib import Path

from snapshot import digest

SCHEMA = "1.4"
CORE = Path(__file__).resolve().parent
GUIDE = CORE / "swarm-guide.md"
WORKER = CORE / "swarm-worker.md"
REFERENCES = {
    "design": ("code-insight", "output.md"),
    "quality": ("code-health", "review.md"),
    "hotspots": ("hotspot-analysis", "statistics.md"),
    "advise": ("refactor-advisor", "tasks.md"),
    "dfx": ("dfx-review", "review.md"),
    "logs": ("log-retention", "retention.md"),
}
FLOW = "追踪入口、触发条件、调用链和实际绑定，区分异步发起和终态。"
ACTION = "回读实际业务动作、提前返回、持久化与事务边界，寻找成功语义的反例。"
FAILURE = "追踪失败、异常与终态记录，核实默认日志级别、定位字段和不可见路径。"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def reference(module):
    name, file = REFERENCES[module]
    skill = CORE.parents[1] if CORE.parent.name == "scripts" else CORE.parent / name
    return skill / "references" / file


def batches(tasks, width, done=()):
    """Return dependency waves. A missing dependency must not silently disappear."""
    if type(width) is not int or not 1 <= width <= 5:
        raise ValueError("每批应为 1 到 5 项")
    finished = set(done)
    left = {t["task_id"]: set(t["depends"]) for t in tasks if t["task_id"] not in finished}
    result = []
    while left:
        ready = sorted(key for key, deps in left.items() if deps <= finished)
        if not ready:
            raise ValueError("任务依赖缺失或成环")
        for i in range(0, len(ready), width):
            result.append(ready[i:i + width])
        for key in ready:
            del left[key]
        finished.update(ready)
    return result


def decide(options, tasks):
    requested, limit, slots = (options[k] for k in ("strategy", "concurrency", "host_slots"))
    if requested not in ("swarm", "auto", "serial", "static") or type(limit) is not int or not 1 <= limit <= 5:
        raise ValueError("调度参数无效")
    if type(slots) is not int or not 0 <= slots <= 5:
        raise ValueError("宿主额度无效")
    width = min(limit, slots)
    if requested == "static":
        return "static", 1, "仅机器取证，跳过语义复核"
    if not tasks:
        reason = "仅统计或无可分派证据，静态分析完成"
    elif requested == "serial":
        reason = "用户指定串行"
    elif len(tasks) == 1:
        reason = "仅一个有效任务"
    elif not slots:
        reason = "宿主未声明原生子 Agent 能力，主助手串行"
    elif width < 2:
        reason = "并发或宿主额度为 1"
    elif requested == "auto" and len(tasks) == 2 and all(len(t["evidence_ids"]) <= 2 for t in tasks):
        reason = "自动策略下的两个轻量候选由主助手直接回读"
    elif all(len(batch) == 1 for batch in batches(tasks, width)):
        reason = "依赖链没有独立任务"
    else:
        return "swarm", width, "独立任务由宿主原生派发"
    return ("serial" if tasks else "static"), 1, reason


def groups(rows, key, maximum=12):
    """Keep related candidates together and bound fan-out on large repositories."""
    by_key = defaultdict(list)
    for row in rows:
        by_key[key(row)].append(row)
    keys = sorted(by_key)
    size = max(1, (len(keys) + maximum - 1) // maximum)
    for i in range(0, len(keys), size):
        yield [row for k in keys[i:i + size] for row in by_key[k]]


def balanced_scenarios(checks):
    """Keep each scenario intact and spread large checklists across the existing task budget."""
    scenes = defaultdict(list)
    for row in checks:
        scenes[row["scenario_id"]].append(row)
    if not scenes:
        return []
    size = (len(scenes) + 11) // 12
    buckets = [[] for _ in range((len(scenes) + size - 1) // size)]
    for key in sorted(scenes, key=lambda k: (-len(scenes[k]), k)):
        min(buckets, key=len).extend(scenes[key])
    return sorted(buckets, key=len, reverse=True)


def tasks_for(root, run):
    mode, repo = run["mode"], run["repo"]
    options = run["review"]
    if options["strategy"] == "static":
        return [], {}
    active = {m: state["files"] for m, state in run["modules"].items()
              if state["status"] != "skipped"}
    tasks, catalog = [], {}
    versions = {"target": run["source"], "base": run["base"], "release": run["release"]}
    for side, version in versions.items():
        if version in ("WORKTREE", "INDEX") and run["comparison"] != "history":
            versions[side] = version + "@" + (run.get("index_hash") if version == "INDEX" else run["snapshot"])

    def load(module, file):
        if file not in active[module]:
            raise ValueError("模块未登记对应证据文件")
        return read(root / file)

    def add(module, row, side="target", version=None, path=None, symbol=None, line=None):
        item = dict(module=module, id=row["id"], path=path or row["path"], side=side,
                    version=version or versions[side], symbol=symbol if symbol is not None else row.get("symbol", ""),
                    line=line if line is not None else row.get("line"))
        if not item["version"] or not item["path"]:
            raise ValueError("证据缺少版本或路径")
        catalog.setdefault(row["id"], []).append(item)

    def task(module, question, scopes, ids, rules=(), depends=()):
        keys = sorted(set(ids))
        if not keys:
            return
        if set(keys) - catalog.keys():
            raise ValueError("任务证据缺失")
        scopes = sorted(set(scopes))
        tasks.append(dict(task_id=f"{repo}-{len(tasks)+1:03}", repo=repo, run_id=run["run_id"],
                          module=module, question=question, subjects=scopes,
                          scope_id=digest([repo, module, scopes, question])[:16],
                          evidence_ids=keys, rules=list(rules), depends=sorted(depends)))

    if "design" in active:
        inv = load("design", "inventory.json")
        focus = {f["path"] for f in inv["files"] if f["reason"] == "范围内"}
        by_path = defaultdict(list)
        entries = []
        with (root / "evidence.jsonl").open(encoding="utf8") as stream:
            for line in stream:
                row = json.loads(line)
                if row["path"] in focus:
                    add("design", row, symbol=row.get("owner") or row.get("name", ""))
                    by_path[row["path"]].append(row["id"])
                    if mode == "views" and row["kind"] in ("endpoint", "job", "event"):
                        entries.append(row)
        scenarios = [s for s in inv.get("scenarios", []) if s["path"] in focus]
        if mode == "views":
            scenarios = [{"id": e["id"], "evidence_ids": by_path[e["path"]]} for e in entries]
        if len(scenarios) == 1 and len(scenarios[0]["evidence_ids"]) >= 8:
            for question in (FLOW, ACTION, FAILURE):
                task("design", question, [scenarios[0]["id"]], scenarios[0]["evidence_ids"])
        elif scenarios:
            for part in groups(scenarios, lambda s: s["id"]):
                task("design", "还原入口、跨模块契约、异常与终态，标注断点。", [s["id"] for s in part],
                     [e for s in part for e in s["evidence_ids"]])
        else:
            for part in groups(by_path, lambda p: p.split("/")[0] if "/" in p else "."):
                task("design", "核对本模块的结构、存储和缺失边界。", part, [e for p in part for e in by_path[p]])

    if "dfx" in active:
        data = load("dfx", "dfx.json")
        for e in data["evidence"].values():
            add("dfx", e, e["side"])
        checks = [c for c in data["checks"] if c["status"] != "不适用"]
        parts = []
        if len({c["path"] for c in checks}) == 1 and len(checks) >= 6:
            # Multiple viewpoints share context for a single complex flow.
            questions = {"audit": FLOW, "security": FLOW, "ipv6": FLOW, "globalization": FLOW,
                         "diagnosis": FAILURE, "retention": FAILURE, "operations": FAILURE}
            for q in (FLOW, ACTION, FAILURE):
                parts.append((q, [c for c in checks if questions.get(c["dimension"], ACTION) == q]))
        else:
            partitions = (balanced_scenarios(checks) if options.get("schema") in ("1.1", "1.2", "1.3", SCHEMA) else
                          groups(checks, lambda c: c["scenario_id"]))
            parts = [("按场景复核适用性、正反证和变更归因，区分静态条件与业务结论。", part)
                     for part in partitions]
        for q, part in parts:
            scopes = {c["scenario_id"] for c in part}
            refs = [i for c in checks if c["scenario_id"] in scopes
                    for key in ("evidence_ids", "support_ids", "counter_ids", "context_ids", "baseline_evidence_ids")
                    for i in c.get(key, [])]
            task("dfx", q, scopes, refs, [{k: c[k] for k in ("id", "rule_id", "rule_version", "attribution")} for c in part])

    if "hotspots" in active and (mode in ("advise", "full") or options["explain"]):
        hot = load("hotspots", "hotspots.json")
        for e in hot["evidence"]:
            for side, field, rev, path in (("base", "old_locations", "parent", "old_path"),
                                           ("target", "locations", "commit", "new_path")):
                locations = e.get(field) or []
                if not locations and ((side == "target" and e["change"] != "D") or
                                      (side == "base" and e["change"] == "D")):
                    locations = [{}]
                for loc in locations:
                    add("hotspots", e, side, e[rev], e.get(path) or e["path"], loc.get("symbol", ""), loc.get("line"))
        if options["explain"] and mode in ("hotspots", "full"):
            for part in groups(hot["growth"] + hot["edits"], lambda x: x["path"].split("/")[0]):
                task("hotspots", "从本地提交的双侧位置解释热点、联动和样本偏差。", [x["path"] for x in part],
                     [i for x in part for i in x["evidence_ids"]])

    if "quality" in active:
        health = load("quality", "code-health.json")
        for e in health["evidence"]:
            add("quality", e)
        if mode in ("quality", "full"):
            for part in groups(health["issues"], lambda x: x["kind"]):
                task("quality", "核对耦合、重复和语义差异，主动找职责隔离等反例。", [x["id"] for x in part],
                     [i for x in part for i in x["evidence_ids"]])

    if "advise" in active:
        candidates = load("advise", "refactor-tasks.json")["tasks"]
        for part in groups(candidates, lambda x: x["kind"]):
            ids = {i for x in part for i in x["evidence_ids"]}
            deps = [t["task_id"] for t in tasks if ids.intersection(t["evidence_ids"])]
            task("advise", "复核收益、成本、风险和重叠，不改变评分，不执行重构。", [x["id"] for x in part],
                 ids, depends=deps)

    if "logs" in active:
        logs = load("logs", "log-retention.json")
        for e in logs["findings"]:
            add("logs", e, symbol=e["kind"])
        for part in groups(logs["policies"], lambda x: x["layer"]):
            layer = part[0]["layer"]
            task("logs", "核对留存策略的层次、加载条件、轮转和清理责任。缺少平台材料时保持未知。",
                 [layer], [p["id"] for p in part])
    return tasks, catalog
