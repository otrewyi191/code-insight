"""Local, read-only Git hotspot statistics, without subjects, identities or patches."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from itertools import combinations
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import time

# Positive signals from short commit titles. Never retain the text or match substrings like "prefix".
FEATURE = re.compile(r"\b(?:feat|feature|features|enhancement|extend|extension|implement|introduce)\b|"
                     r"新增(?:需求|功能|特性|接口|支持|模块)?|新需求|新特性|需求(?:实现|开发)|功能(?:开发|扩展|增强)|支持新增", re.I)
FIX = re.compile(r"\b(?:fix|fixes|bugfix|hotfix|repair|revert|regression)\b|修复|修正|修补|故障|缺陷|回退|回滚", re.I)
REVERT = re.compile(r"^\s*(?:revert\b|回退|回滚)", re.I)
SHA = re.compile(rb"(?:[a-f0-9]{40}|[a-f0-9]{64})\Z")
BATCH = 96
MAX_PAIRS = 200


def _git(root, *args, payload=None):
    # No project hooks, external diff programs, text conversion, or fetching missing objects.
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="")
    cmd = ["git", "--no-pager", "--no-optional-locks", "--no-replace-objects",
           "-c", "core.fsmonitor=false", "-c", "protocol.allow=never",
           "-c", "log.showSignature=false", "-c", "color.ui=false", "-C", str(root)]
    return subprocess.run(cmd + list(args), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          env=env, input=payload or b"", timeout=45, check=True).stdout


def _commits(root, head, start, end, limit, details=False):
    opts = ("log", "-z", "--topo-order", "--no-notes", "--no-decorate", "--no-patch",
            "--format=%H%x00%P%x00%ct%x00%s", "--encoding=utf-8", f"--max-count={limit+1}",
            f"--until={_date(end)}")
    fallback = False
    try:
        stream = _git(root, *opts, f"--since-as-filter={_date(start)}", head, "--")
    except subprocess.CalledProcessError:
        # --since-as-filter was introduced after --since. Older clients may stop at skewed dates.
        stream = _git(root, *opts, f"--since={_date(start)}", head, "--")
        fallback = True
    parts = stream.split(b"\0")
    if parts.pop() != b"" or len(parts) % 4:
        raise ValueError("invalid history format")
    rows = []
    for i in range(0, len(parts), 4):
        oid, parents, stamp, title = parts[i:i+4]
        if not SHA.fullmatch(oid):
            raise ValueError("invalid object id")
        title = title.decode("utf8", "replace")
        feat = not REVERT.search(title) and bool(FEATURE.search(title))
        extra = ()
        if details:
            # Keep only an opaque local grouping key. Ticket presence is not proof of scope.
            import hashlib
            refs = re.findall(r"(?i)(?<![a-z0-9])(?:req|story|feature|需求|需求单)[-_ #：:]*(?:[a-z]+-)?\d{1,12}\b", title)
            refs += re.findall(r"(?<![\w-])[A-Z]{2,10}-\d{1,12}\b", title)
            tags = tuple(sorted({hashlib.sha256(re.sub(r"[ _#:：-]", "", ref.lower()).encode()).hexdigest()[:16] for ref in refs}))
            extra = (bool(REVERT.search(title)), tags, bool(re.search(r"(?i)(?:merge request |!|MR[-# ]+)\d+",title)))
        rows.append((oid, parents.split(), int(stamp), feat, bool(FIX.search(title)))+extra)
    return rows[:limit], len(rows) > limit, fallback


def _diffs(root, ids):
    """Join the NUL-delimited raw status and numstat by exact path, including rename tuples."""
    if not ids:
        return {}
    blob = _git(root, "diff-tree", "--stdin", "-r", "--numstat", "--raw", "-z",
                "--no-ext-diff", "--no-textconv", "--no-relative", "--find-renames=50%",
                "-l500", "--ignore-submodules=all", "--no-color",
                payload=b"\n".join(ids)+b"\n")
    tokens = blob.split(b"\0")
    changes = {}
    i = 0
    while i < len(tokens)-1:
        oid = tokens[i]
        i += 1
        if not SHA.fullmatch(oid) or oid not in ids:
            raise ValueError("invalid changeset")
        raw = {}
        while tokens[i].startswith(b":"):
            code = tokens[i].rsplit(b" ", 1)[-1][:1]
            old = new = tokens[i+1]
            i += 2
            if code in (b"R", b"C"):
                new = tokens[i]
                i += 1
            raw[(old, new)] = code
        rows = []
        while tokens[i] and not SHA.fullmatch(tokens[i]):
            added, deleted, path = tokens[i].split(b"\t", 2)
            i += 1
            if path:
                old = new = path
            else:
                old, new = tokens[i:i+2]
                i += 2
            code = raw.pop((old, new), None)
            if not code:
                raise ValueError("numstat and raw status disagree")
            binary = b"-" in (added, deleted)
            rows.append((code, old, new, 0 if binary else int(added), 0 if binary else int(deleted), binary))
        if raw:
            raise ValueError("missing numstat")
        changes[oid] = rows
    return changes


def _sample(samples, sha):
    if len(samples) < 5:
        samples.append(sha)


def _file(path):
    return dict(path=path, touches=0, active_days=set(), adds=0, deletes=0, edit_commits=0,
                feature_commits=0, growth_commits=0, new_commits=0, rename_commits=0, fixes=0,
                shas=[], edit_shas=[], feature_shas=[], growth_shas=[], new_shas=[], rename_shas=[],
                feature_days=set(), edit_days=set(), new_days=set(), growth_days=set())


def _date(stamp):
    return datetime.fromtimestamp(stamp, tz=timezone.utc).isoformat()


def scan(root: Path, days: int, limit: int, paths: set[str]) -> dict:
    """Return aggregate evidence for current allowlisted files; never include historic names."""
    end = int(time.time())
    requested = (days, limit)
    days = max(1, min(int(days), 36500))
    limit = max(1, min(int(limit), 100000))
    start = max(0, end - days * 86400)
    notes = []
    if requested != (days, limit):
        notes.append(f"窗口及采样参数已约束至 {days} 天、{limit} 条。")
    excluded = Counter(merges=0, roots=0, bulk=0, no_match=0, binary_files=0, no_line_change=0)
    result = dict(status="unavailable", days=days, limit=limit, commits=0, inspected=0,
                  shallow=False, truncated=False, head=None, window_start=_date(start),
                  window_end=_date(end), excluded=excluded, notes=notes,
                  files=[], directories=[], pairs=[])
    root = Path(root).resolve()
    try:
        head = _git(root, "rev-parse", "--verify", "HEAD^{commit}").strip()
        if not SHA.fullmatch(head):
            raise ValueError("invalid HEAD")
        result["head"] = head[:12].decode("ascii")
        result["shallow"] = _git(root, "rev-parse", "--is-shallow-repository").strip() == b"true"
        prefix = _git(root, "rev-parse", "--show-prefix").rstrip(b"\r\n")
        history, result["truncated"], fallback = _commits(root, head.decode("ascii"), start, end, limit)
    except (OSError, subprocess.SubprocessError, ValueError, OverflowError):
        notes.append("Git 不可用、目录没有可读的 HEAD，或读取历史失败。仅可分析当前代码，不能据此判定修改频率。")
        return result

    result["status"] = "ok"
    notes.extend([
        "统计 HEAD 可达历史，按提交人时间取 UTC 窗口，按拓扑顺序限量。上限作用于整个所在仓库，未提交内容不计。",
        "排除合并提交、无父提交的初始导入、涉及至少 30 个文件或新增至少 10 个且占比达 80% 的批次。纯移动、二进制及零行变更不计触达。",
        "需求信号按标题关键词分类，历史新增按 A 状态，净扩展按存量文件增行多于删行，存量改动按发生删行。各项可重叠，删行包含重排与格式化，不能据此断言缺陷。",
        "按 Git 50% 相似度跟踪重命名。以当前文件名归属直接目录。合并冲突解决、拆分、复制、未提交改名及大幅重写可能造成历史缺口。",
        "共同修改仅取至少两次同改的存量文件对。confidence 为同改提交数除以两文件存量触达提交的并集大小。"
    ])
    if requested != (days, limit):
        result["status"] = "partial"
    if result["shallow"]:
        result["status"] = "partial"
        notes.append("浅克隆只包含本机历史，浅边界提交按无父提交排除，频次可能偏低。")
    if result["truncated"]:
        result["status"] = "partial"
        notes.append(f"窗口内可达提交超过上限，仅读取拓扑顺序前 {limit} 条，频次仅覆盖已读部分。")
    if fallback:
        result["status"] = "partial"
        notes.append("Git 使用兼容时间过滤，时间戳倒序的历史可能漏计。")

    current = {prefix + p.encode("utf-8", "surrogateescape"): p for p in paths
               if p.lower().endswith((".py", ".java")) and not PurePosixPath(p).is_absolute()
               and ".." not in PurePosixPath(p).parts}
    files, dirs, pairs, existing_commits = {}, {}, Counter(), {}
    # Each frontier commit maps prior names to present-day files. None closes a lineage at creation.
    queue = {}
    wanted = {row[0] for row in history}
    for i in range(0, len(history), BATCH):
        batch = history[i:i+BATCH]
        try:
            changes = _diffs(root, [oid for oid, parents, *_ in batch if len(parents) == 1])
        except (OSError, subprocess.SubprocessError, ValueError, IndexError, OverflowError):
            result["status"] = "partial" if result["inspected"] else "unavailable"
            result["truncated"] = True
            notes.append("读取差异失败或超时，统计截止于最后一个完整批次。")
            break
        for oid, parents, stamp, feat, fix in batch:
            result["inspected"] += 1
            lineage = queue.pop(oid, {})
            sha = oid[:12].decode("ascii")
            if not parents:
                excluded["roots"] += 1
                continue
            if len(parents) > 1:
                excluded["merges"] += 1
                for parent in parents:
                    if parent in wanted:
                        queue.setdefault(parent, lineage.copy())
                continue
            rows = changes.get(oid, [])
            count_a = sum(r[0] == b"A" for r in rows)
            bulk = len(rows) >= 30 or (count_a >= 10 and 5*count_a >= 4*len(rows))
            if bulk:
                excluded["bulk"] += 1
            updates, entries = {}, {}
            for code, old, new, a, d, binary in rows:
                path = lineage.get(new, current.get(new))
                if code == b"D":
                    if path:
                        updates[new] = None
                    continue
                if code == b"R":
                    if path:
                        updates[new] = None
                    if path or old in current or old in lineage:
                        updates[old] = path
                elif path and code in (b"A", b"C"):
                    updates[new] = None
                if not path:
                    continue
                if code == b"R":
                    f = files.setdefault(path, _file(path))
                    f["rename_commits"] += 1
                    _sample(f["rename_shas"], sha)
                if bulk:
                    continue
                if binary:
                    excluded["binary_files"] += 1
                elif a + d == 0:
                    excluded["no_line_change"] += 1
                else:
                    entries[path] = (code, a, d)
            lineage.update(updates)
            parent = parents[0]
            if parent in wanted:
                if parent in queue:
                    # At branch joins prefer the live predecessor over a rename/new-file tombstone.
                    for old, path in lineage.items():
                        if path is not None or old not in queue[parent]:
                            queue[parent][old] = path
                else:
                    queue[parent] = lineage
            if bulk:
                continue
            if not entries:
                excluded["no_match"] += 1
                continue
            result["commits"] += 1
            existing, dir_edits = [], {}
            for path, (code, a, d) in entries.items():
                f = files.setdefault(path, _file(path))
                f["touches"] += 1
                f["active_days"].add(stamp // 86400)
                f["adds"] += a
                f["deletes"] += d
                f["fixes"] += int(fix)
                _sample(f["shas"], sha)
                new_file = code in (b"A", b"C")
                edited = not new_file and d > 0
                for signal, on in (("new", new_file), ("feature", feat), ("edit", edited),
                                   ("growth", not new_file and a > d)):
                    if on:
                        f[signal+"_commits"] += 1
                        f[signal+"_days"].add(stamp // 86400)
                        _sample(f[signal+"_shas"], sha)
                if not new_file:
                    existing.append(path)
                    existing_commits.setdefault(path, {})[sha] = True
                name = str(PurePosixPath(path).parent)
                directory = dirs.setdefault(name, dict(path=name, touches=0, files=set(), edit_commits=0,
                                                       feature_commits=0, adds=0, deletes=0, shas=[]))
                directory["files"].add(path)
                directory["adds"] += a
                directory["deletes"] += d
                dir_edits[name] = dir_edits.get(name, False) or edited
            for name, changed in dir_edits.items():
                directory = dirs[name]
                directory["touches"] += 1
                directory["feature_commits"] += int(feat)
                directory["edit_commits"] += int(changed)
                _sample(directory["shas"], sha)
            pairs.update(combinations(sorted(existing), 2))
    for f in files.values():
        for key in ("active_days", "feature_days", "edit_days", "growth_days", "new_days"):
            f[key] = len(f[key])
    for d in dirs.values():
        d["files"] = len(d["files"])
    ranking = lambda item: (-item["edit_commits"], -item["touches"], item["path"])
    result["files"] = sorted(files.values(), key=ranking)
    result["directories"] = sorted(dirs.values(), key=ranking)
    repeated = []
    for (a, b), together in pairs.items():
        if together < 2:
            continue
        union = sum(files[p]["touches"] - files[p]["new_commits"] for p in (a, b)) - together
        repeated.append((-together, -round(together / union, 4), a, b))
    for neg_together, neg_confidence, a, b in sorted(repeated)[:MAX_PAIRS]:
        samples = []
        for sha in existing_commits[a]:
            if sha in existing_commits[b]:
                _sample(samples, sha)
            if len(samples) >= 5:
                break
        result["pairs"].append(dict(a=a, b=b, together=-neg_together, confidence=-neg_confidence, shas=samples))
    if len(repeated) > MAX_PAIRS:
        notes.append(f"共同修改文件对只展示按同改次数排序的前 {MAX_PAIRS} 对。")
    if not result["commits"]:
        notes.append("当前样本没有命中有效提交。检查窗口、白名单、批量提交排除及本地历史完整性。")
    return result
