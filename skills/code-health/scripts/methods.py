"""Method-level samples from historical post-images only. No checkout or target imports."""
from __future__ import annotations

import ast
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
import re
import subprocess

from history import _git


def _python(text):
    stack = [(ast.parse(text), "")]
    while stack:
        node, prefix = stack.pop()
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            name = prefix + node.name
            if not isinstance(node, ast.ClassDef):
                first = min([node.lineno] + [d.lineno for d in node.decorator_list])
                yield first, node.end_lineno or node.lineno, name
            prefix = name + "."
        stack.extend((child, prefix) for child in ast.iter_child_nodes(node))


_JAVA = re.compile(r'//[^\r\n]*|/\*[\s\S]*?(?:\*/|\Z)|"""[\s\S]*?(?:"""|\Z)|'
                   r'"(?:\\.|[^"\\\r\n])*"|\'(?:\\.|[^\'\\\r\n])*\'|[\w$]+|[^\s]')
_SKIP = {"if", "for", "while", "switch", "catch", "try", "new", "synchronized", "return",
         "assert", "throw", "super", "this"}


def _java(text):
    # Only declarations immediately inside a named type. Exclude comments, strings,
    # anonymous classes, control blocks, calls, ambiguous overloads and single-line collisions.
    words, lines = [], []
    prev = 0
    line = 1
    for m in _JAVA.finditer(text):
        line += text.count("\n", prev, m.start())
        prev = m.start()
        if m[0].startswith(("//", "/*", '"', "'")):
            continue
        words.append(m[0])
        lines.append(line)
    stack, parens, closed = [], [], {}
    begin = 0
    for i, token in enumerate(words):
        if token == "(":
            parens.append(i)
        elif token == ")" and parens:
            closed[i] = parens.pop()
        elif token == ";":
            begin = i+1
        elif token == "{":
            typename = ""
            fn = None
            for j in range(begin, i-1):
                if words[j] in {"class", "enum", "record", "interface"} and (
                        j == 0 or words[j-1] != ".") and re.fullmatch(r"[\w$]+", words[j+1]):
                    typename = words[j+1]
                    break
            if not typename and stack and stack[-1][0]:
                end = i-1
                if words[end] != ")":
                    if "throws" in words[begin:i]:
                        end = words.index("throws", begin, i)-1
                    else:
                        end = -1
                j = closed.get(end, -1)-1
                if (j >= begin and words[j] not in _SKIP and re.fullmatch(r"[\w$]+", words[j])
                        and (j == begin or words[j-1] not in {"new", ".", "@"})):
                    owner = ".".join(name for name, _ in stack if name)
                    fn = (lines[begin], owner+"."+words[j])
            stack.append((typename, fn))
            begin = i+1
        elif token == "}":
            if stack:
                _, fn = stack.pop()
                if fn:
                    yield fn[0], lines[i], fn[1]
            begin = i+1


def _symbols(snapshot, patch, python):
    # Smallest enclosing definition wins for nested functions. Ambiguous lines are ignored.
    spans = list((_python if python else _java)(snapshot))
    counts = Counter(n for _, _, n in spans)
    owner = {}
    for start, end, symbol in sorted(spans, key=lambda x: x[1]-x[0], reverse=True):
        for line in range(start, end+1):
            if not python and line in owner:
                owner[line] = None
            else:
                owner[line] = symbol if counts[symbol] == 1 else None
    hits = set()
    for m in re.finditer(rb"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", patch, re.M):
        start, length = int(m[1]), int(m[2] or b"1")
        for line in range(start, start+length):
            name = owner.get(line)
            if name and len(name) <= 200:
                hits.add(name)
    return hits


def sample(root: Path, history_dict: dict) -> list[dict]:
    """Sample up to five commits per path. Missing, new, renamed, deleted-only and
    unparseable changes give no hits. The denominator counts attempted samples.
    Same-name methods may have evolved across sampled versions. No source leaves this function.
    """
    candidates = [x for x in history_dict.get("files", [])
                  if max(x["edit_commits"], x["feature_commits"]) and len(x.get("shas", [])) >= 2]
    candidates.sort(key=lambda x: (-max(x["edit_commits"], x["feature_commits"]),
                                   -x["touches"], x["path"]))
    errors = (OSError, ValueError, SyntaxError, RecursionError, OverflowError, subprocess.SubprocessError)
    if not candidates:
        return []
    try:
        prefix = _git(root, "rev-parse", "--show-prefix").decode("utf-8").rstrip("\r\n")
    except errors:
        return []
    rows = []
    for item in candidates[:8]:
        path = item["path"]
        if (not path.lower().endswith((".java", ".py")) or PurePosixPath(path).is_absolute()
                or ".." in PurePosixPath(path).parts or "\0" in path):
            continue
        samples = list(dict.fromkeys(sha for sha in item["shas"]
                                     if re.fullmatch(r"[a-f0-9]{7,64}", sha)))[:5]
        hits = defaultdict(list)
        for sha in samples:
            try:
                obj = sha+":"+prefix+path
                size = int(_git(root, "cat-file", "-s", obj))
                if size <= 0 or size > 1024*1024:
                    continue
                patch = _git(root, "--literal-pathspecs", "diff-tree", "--no-commit-id",
                             "--no-ext-diff", "--no-textconv", "--no-renames", "--diff-filter=M",
                             "--no-color", "--inter-hunk-context=0", "-U0", sha, "--", path)
                if b"@@ " not in patch:
                    continue
                snapshot = _git(root, "cat-file", "blob", obj).decode("utf-8-sig")
                for symbol in _symbols(snapshot, patch, path.lower().endswith(".py")):
                    hits[symbol].append(sha)
            except errors:
                continue
        for symbol, shas in hits.items():
            if len(shas) >= 2:
                rows.append(dict(path=path, symbol=symbol, hits=len(shas), sampled=len(samples), shas=shas))
    return sorted(rows, key=lambda x: (-x["hits"], x["path"], x["symbol"]))
