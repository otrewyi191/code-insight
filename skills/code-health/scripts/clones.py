"""Conservative clone, naming and semantic hints for Python and Java.

The scanner keeps digests, positions and identifiers, never literal values in
the returned findings. Signatures preserve calls, attribute names, operators
and constants. Similarities require human review before extracting a helper.
"""
import ast
from collections import Counter, defaultdict
from hashlib import blake2b
import re

# Limit extra indexing memory on large monorepos. Continue looking for full
# implementations even if the separate budget for partial clones fills up.
_MAX_METHODS, _MAX_WINDOWS, _MAX_PEERS = 120000, 160000, 12
_BAD_FUNCTIONS = re.compile(
    r"(?:foo|bar|baz|func(?:tion)?|do(?:it|stuff|something|work|other)|temp|tmp|xxx|"
    r"processdata|handledata|dealdata|method|myfunction|helper|testmethod)\d*$", re.I)
_BAD_LOCALS = re.compile(r"(?:tmp|temp|foo|bar|baz|xxx|val|obj|stuff|var|data\d+|res\d+)\d*$", re.I)
_NUMBER = re.compile(r"(?:0[xX][0-9a-fA-F_]+|\d[\d_]*(?:\.\d[\d_]*)?)[fFdDlL]?$")


def _hash(data):
    return blake2b(data, digest_size=16).digest()


def _finding(kind, path, line, symbol, detail, action, benefit):
    return dict(kind=kind, path=path, line=line, symbol=symbol, detail=detail,
                action=action, benefit=benefit)


def _semantics(path, line, symbol, size, flags, locals_used, constants):
    """At most one naming hint per method, to avoid noisy inventories."""
    name = symbol.rsplit(".", 1)[-1].replace("_", "")
    if size >= 18 and _BAD_FUNCTIONS.fullmatch(name):
        yield _finding("naming", path, line, symbol,
                       "方法名较泛，无法直接辨别其业务对象和动作。需确认是否受框架或外部契约约束。",
                       "结合调用方和返回值确定业务动词与对象，先重命名内部实现，保留外部入口。",
                       "检查重命名后的调用点能否直接说明用途，并回归原有接口与反射绑定。")
    elif size >= 38:
        vague = [(decl, var) for var, (decl, uses) in locals_used.items()
                 if uses >= 3 and _BAD_LOCALS.fullmatch(var)]
        if vague:
            decl, var = min(vague)
            yield _finding("naming", path, decl, symbol,
                           f"局部变量 {var} 在较长方法中至少出现 3 次，名称缺少业务含义。",
                           "确认该变量在各分支的角色后，先在当前作用域内改为业务名，避免改变序列化键名。",
                           "比较重命名前后同一输入的输出与副作用，确认调用方契约保持不变。")
    if flags >= 2:
        yield _finding("semantics", path, line, symbol,
                       f"声明中存在 {flags} 个布尔形参，需核查调用方是否依赖多个位置开关。",
                       "先列出有效开关组合并补测试。对容易混淆的调用使用具名选项或枚举，保留兼容入口。",
                       "复核调用点的位置布尔实参数量，回归有效组合、默认值和非法组合。")
    repeated = [sorted(pos) for pos in constants.values() if len(pos) >= 3]
    if repeated:
        positions = min(repeated, key=lambda pos: (-len(pos), pos[0]))
        where = "、".join(str(x) for x in positions[:5])
        yield _finding("semantics", path, positions[0], symbol,
                       f"同一数值字面量出现在 {len(positions)} 个不同源码行，行号含 {where}。业务含义尚需核实。",
                       "只合并同一单位和业务规则下的重复数值，提取带单位的常量，保留不同语义的独立定义。",
                       "核对同一规则的定义点是否减少，并用阈值上下界、等于阈值的用例检查行为。")


class _Index:
    def __init__(self):
        self.whole = {}
        self.windows = {}
        self.matches = {}

    def remember(self, bucket, key, where, full):
        limit = _MAX_METHODS if full else _MAX_WINDOWS
        first = bucket.get(key)
        if first is None:
            if len(bucket) < limit:
                bucket[key] = where
            return
        # Ignore overlapping runs in the same method. Include declaration line
        # in method identity so overloads can still be compared.
        if first[:3] == where[:3]:
            return
        group = self.matches.setdefault((full, key), [first])
        if len(group) <= _MAX_PEERS and not any(p[:3] == where[:3] for p in group):
            group.append(where)

    def compare(self, path, function_line, symbol, units, language):
        # Units are (source_line, normalised digest, lexical/AST complexity).
        if not units:
            return
        key = (path, function_line, symbol)
        total = sum(u[2] for u in units)
        if (total >= 18 and len(units) >= 2) or (total >= 32 and language != b"java"):
            digest = _hash(language + b"".join(u[1] for u in units))
            self.remember(self.whole, digest, key + (function_line,), True)
        if len(units) < 4:
            return
        for i in range(len(units) - 3):
            part = units[i:i+4]
            if sum(u[2] for u in part) < 24 or part[-1][0] - part[0][0] < 2:
                continue
            digest = _hash(language + b"".join(u[1] for u in part))
            self.remember(self.windows, digest, key + (part[0][0],), False)

    def duplicates(self):
        covered = set()
        # Prefer full methods over windows. Report one shared window for each
        # pair of routines even when long repeated blocks yield many hits.
        for exact in (True, False):
            for (full, _), group in self.matches.items():
                if full != exact:
                    continue
                first = group[0]
                peers = []
                for p in group[1:]:
                    pair = (first[:3], p[:3])
                    if pair in covered:
                        continue
                    peers.append(dict(path=p[0], line=p[3], symbol=p[2]))
                    covered.add(pair)
                if not peers:
                    continue
                unit = "方法主体" if exact else "连续四个语句片段"
                row = _finding("duplicate", first[0], first[3], first[2],
                               f"{unit}在归一化局部标识符后匹配，列出 {len(peers)} 个其他位置。仅为结构相似候选。",
                               "对照调用方、事务、异常和副作用。若规则相同，先为两端补等价测试，再提取最小共享函数，逐处替换。",
                               "比较相同业务规则的独立维护位置数量，复跑各调用方正常、边界和失败用例。")
                row["peers"] = peers
                yield row


def _python(path, text, index):
    tree = ast.parse(text, filename=path)
    def walk(node, owner):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                yield from walk(child, owner + child.name + ".")
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if not child.name.startswith("test_"):
                    yield from _py_function(path, child, owner + child.name, index)
                # Nested functions are left for review. Mutating their names
                # while normalising an outer function would distort scope.
            else:
                yield from walk(child, owner)
    yield from walk(tree, "")


def _py_function(path, node, symbol, index):
    a = node.args
    args = a.posonlyargs + a.args + a.kwonlyargs
    defaults = [None] * (len(a.posonlyargs) + len(a.args) - len(a.defaults)) + a.defaults + a.kw_defaults
    flags = sum((isinstance(arg.annotation, ast.Name) and arg.annotation.id == "bool") or
                (isinstance(arg.annotation, ast.Constant) and arg.annotation.value == "bool") or
                (isinstance(default, ast.Constant) and type(default.value) is bool)
                for arg, default in zip(args, defaults))
    body = node.body
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
        body = body[1:]
    nodes = [n for stmt in body for n in ast.walk(stmt)]
    renamed = {arg.arg: "$p%d" % i for i, arg in enumerate(args)}
    decl, uses, nums = {}, Counter(), defaultdict(set)
    complex_scope = False
    for sub in nodes:
        if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                            ast.Global, ast.Nonlocal, ast.Lambda)):
            complex_scope = True
        if isinstance(sub, ast.Name):
            uses[sub.id] += 1
            if isinstance(sub.ctx, ast.Store) and sub.id not in renamed:
                renamed[sub.id] = "$v%d" % len(decl)
                decl[sub.id] = sub.lineno
        if isinstance(sub, ast.Constant) and type(sub.value) in {float, int} and sub.value not in {0, 1, 2}:
            nums[(type(sub.value), sub.value)].add(sub.lineno)
    if complex_scope:
        # Don't pool a nested function's locals or constants with its parent's.
        nums.clear()
        decl.clear()
    variables = {s: (pos, uses[s]) for s, pos in decl.items()}
    yield from _semantics(path, node.lineno, symbol, len(nodes), flags, variables, nums)
    if complex_scope or len(nodes) < 18:
        return
    # The tree is private to this scan. Attribute names and keyword names are
    # intentionally retained to distinguish calls with different contracts.
    for sub in nodes:
        if isinstance(sub, ast.Name):
            sub.id = renamed.get(sub.id, sub.id)
    units = []
    for stmt in body:
        rep = ast.dump(stmt, include_attributes=False).encode("utf-8", "backslashreplace")
        units.append((stmt.lineno, _hash(rep), sum(1 for _ in ast.walk(stmt))))
    index.compare(path, node.lineno, symbol, units,
                  b"async" if isinstance(node, ast.AsyncFunctionDef) else b"py")


# Linear lexical split. Keep literals opaque, skip comments and whitespace,
# and preserve multi-character operators when comparing two Java methods.
_JAVA = re.compile(
    r'//[^\n]*|/\*[\s\S]*?(?:\*/|\Z)|"""[\s\S]*?(?:"""|\Z)|'
    r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|'
    r'0[xX][0-9a-fA-F_]+[lL]?|\d[\d_]*(?:\.\d[\d_]*)?[fFdDlL]?|'
    r'[\w$]+|==|!=|&&|\|\||\+\+|--|->|::|<=|>=|[+*/%-]=|\S')
_IDENT = re.compile(r"[^\W\d][\w$]*$|\$[\w$]+$")
_CONTROL = set("if for while switch synchronized catch try super this new return throw else do".split())
_PRIMITIVES = set("boolean int long float double short byte char var".split())


def _java(path, text, index):
    words, lines = [], []
    pairs, opens = {}, []
    number, offset = 1, 0
    for match in _JAVA.finditer(text):
        number += text.count("\n", offset, match.start())
        offset = match.start()
        token = match[0]
        if token.startswith(("//", "/*")):
            continue
        i = len(words)
        words.append(token)
        lines.append(number)
        if token in {"(", "{"}:
            opens.append(i)
        elif token in {")", "}"} and opens:
            begin = opens.pop()
            if words[begin] != ({"}":"{", ")":"("}[token]):
                return  # incomplete source, no reliable boundary
            pairs[begin] = i
            pairs[i] = begin
    classes, i = [], 0
    while i < len(words):
        while classes and i > classes[-1][0]:
            classes.pop()
        w = words[i]
        if w in {"class", "interface", "record", "enum"} and i+1 < len(words) and _IDENT.fullmatch(words[i+1]):
            for pos in range(i+2, min(i+128, len(words))):
                if words[pos] in {";", "{"}:
                    if words[pos] == "{" and pos in pairs:
                        classes.append((pairs[pos], words[i+1]))
                    break
        if w != "{" or i not in pairs or not i:
            i += 1
            continue
        # Methods may declare checked exceptions before the opening brace.
        close = i-1
        if words[close] != ")":
            while close > 0 and words[close] not in {"throws", ")", "{", "}", ";", "=", "->"} and i-close < 60:
                close -= 1
            if words[close] != "throws":
                i += 1
                continue
            close -= 1
        start = pairs.get(close, -1)
        if start < 1 or words[close] != ")" or words[start-1] in _CONTROL or not _IDENT.fullmatch(words[start-1]) or (start > 1 and words[start-2] in {".", "new", "@", "record"}):
            i += 1
            continue
        symbol = ".".join([c[1] for c in classes] + [words[start-1]])
        yield from _java_function(path, words, lines, start, close, i, pairs[i], symbol, index)
        i = pairs[i] + 1


def _java_function(path, words, lines, start, close, begin, end, symbol, index):
    renamed, flags = {}, 0
    for j in range(start+2, close):
        if words[j+1] in {",", ")"} and _IDENT.fullmatch(words[j]) and words[j-1] != ".":
            renamed[words[j]] = "$p%d" % len(renamed)
            if words[j-1] in {"boolean", "Boolean"}:
                flags += 1
    nums, decl, uses = defaultdict(set), {}, Counter()
    units, chunk = [], []
    line = lines[start-1]
    for j in range(begin+1, end):
        token = words[j]
        prev = words[j-1]
        if not chunk:
            line = lines[j]
        if _IDENT.fullmatch(token) and prev != "." and words[j+1] != "(":
            uses[token] += 1
            if (words[j+1] == "=" and token not in renamed and
                    (prev in _PRIMITIVES or (_IDENT.fullmatch(prev) and prev[0].isupper()))):
                renamed[token] = "$v%d" % len(decl)
                decl[token] = lines[j]
            token = renamed.get(token, token)
        elif _NUMBER.fullmatch(token) and token.rstrip("dDfFlL") not in {"0","1","2","0.0","1.0","2.0"}:
            nums[token].add(lines[j])
        chunk.append(token)
        if token == ";":
            units.append((line, _hash("\x00".join(chunk).encode("utf-8", "backslashreplace")), len(chunk)))
            chunk = []
    if chunk and units:
        previous, digest, size = units.pop()
        units.append((previous, _hash(digest + "\x00".join(chunk).encode("utf-8", "backslashreplace")), size+len(chunk)))
    variables = {s: (pos, uses[s]) for s, pos in decl.items()}
    yield from _semantics(path, lines[start-1], symbol, end-begin-1, flags, variables, nums)
    index.compare(path, lines[start-1], symbol, units, b"java")


def analyze(sources):
    """Consume (relative path, source text) once. Never execute target code."""
    index, findings = _Index(), []
    for path, text in sources:
        path = str(path).replace("\\", "/")
        if re.search(r"(?:^|/)(?:tests?|generated|generated-sources)/|(?:^|/)test_[^/]*\.py$|(?:_test\.py|Tests?\.java)$", path):
            continue
        try:
            if path.endswith(".py"):
                findings.extend(_python(path, text, index))
            elif path.endswith(".java"):
                findings.extend(_java(path, text, index))
        except (SyntaxError, ValueError, RecursionError, OverflowError):
            # The primary inventory owns coverage and parse-error reporting.
            continue
    findings.extend(index.duplicates())
    return sorted(findings, key=lambda r: (r["path"], r["line"], r["kind"], r["symbol"]))
