"""Read-only, single-file AST inventory for Python 3.9+.

Only identifiers, schema symbols, sanitised paths and selected numeric flags
are reported. We never import the target, evaluate expressions, or unparse
its source. Evidence is local to this file, not proof of runtime behaviour.
"""
import ast
import re
from urllib.parse import urlsplit

_HTTP = {"get", "post", "put", "patch", "delete", "head", "options", "trace"}
_CLIENTS = {"requests", "httpx", "aiohttp", "urllib3", "urllib", "http"}
_DFX = {
    "重试策略": "retry retry_if_exception_type retry_if_exception wait_exponential stop_after_attempt on_exception autoretry_for Retry",
    "超时控制": "wait_for timeout timeout_at ClientTimeout Timeout TimeoutError",
    "事务边界": "atomic transaction begin begin_nested commit rollback on_commit",
    "并发与隔离": "Lock RLock Semaphore BoundedSemaphore ThreadPoolExecutor ProcessPoolExecutor TaskGroup Queue",
    "异步任务": "create_task ensure_future gather run_in_executor to_thread BackgroundTasks add_task",
    "限流或熔断": "limit rate_limit throttle circuit breaker CircuitBreaker",
    "权限与鉴权": "login_required permission_required user_passes_test requires_auth Security OAuth2PasswordBearer require_auth check_permission",
    "诊断与指标": "getLogger get_logger get_tracer start_as_current_span Counter Summary Histogram Gauge",
    "缓存": "cache lru_cache cached_property cached cache_page cache_response",
    "幂等或并发写保护线索": "get_or_create update_or_create select_for_update with_for_update",
}
_RULE = {key: desc for desc, words in _DFX.items() for key in words.split()}
_PATH_WORDS = re.compile(r"(?i)^(?:password|passwd|secret|token|access[_-]?token|api[_-]?key|private[_-]?key|auth[_-]?token|bearer|signature|access[_-]?key)$")
_SQL_TYPE = re.compile(r"^[^\W\d]\w*(?:\.[^\W\d]\w*){0,2}$")


def _ref(n):
    """Extract symbolic identifiers only. In particular ignore string literals."""
    if isinstance(n, ast.Name):
        return n.id
    if isinstance(n, ast.Attribute):
        parent = _ref(n.value)
        return (parent + "." if parent else "") + n.attr
    if isinstance(n, ast.Call):
        return _ref(n.func)
    if isinstance(n, ast.Subscript):
        return _ref(n.value)
    return ""


def _kw(call, key, pos=None):
    if isinstance(call, ast.Call):
        for kw in call.keywords:
            if kw.arg == key:
                return kw.value
        if pos is not None and pos < len(call.args):
            return call.args[pos]


def _string(n):
    if isinstance(n, ast.Constant) and isinstance(n.value, str):
        return n.value
    return ""


def _literal_id(n):
    s = _string(n)
    return s if len(s) <= 120 and _SQL_TYPE.fullmatch(s) else ""


def _path(n):
    """Discard authorities, credentials, query strings and opaque segments."""
    if isinstance(n, ast.JoinedStr):
        raw = "".join(_string(x) if isinstance(x, ast.Constant) else "{var}" for x in n.values)
    elif isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
        raw = (_string(n.left) or "{var}") + (_string(n.right) or "{var}")
    elif isinstance(n, ast.Constant) and isinstance(n.value, str):
        raw = n.value
    elif n is None:
        return ""
    else:
        return "{dynamic}"
    try:
        raw = urlsplit(raw).path
    except ValueError:
        return "{dynamic}"
    parts = []
    hide = False
    for part in raw.split("/")[:40]:
        if hide or len(part) > 45 or re.search(r"[\s@=;&\x00-\x1f]|[A-Fa-f0-9]{16,}|\d{7,}", part):
            parts.append("{redacted}")
        elif re.fullmatch(r"[\w\-.:]+|\{[\w.:\-]+\}|<[\w.:\-]+>|", part):
            parts.append(part)
        else:
            parts.append("{pattern}")
        hide = bool(_PATH_WORDS.fullmatch(part))
    return "/".join(parts)[:400]


def _join(*parts):
    value = "/".join(s.strip("/") for s in parts if s.strip("/"))
    return "/" + value + ("/" if value and next((s for s in reversed(parts) if s), "").endswith("/") else "")


def _methods(n, fallback="ANY"):
    if isinstance(n, (ast.List, ast.Tuple, ast.Set)):
        values = [_string(e).lower() for e in n.elts]
        return sorted({s.upper() for s in values if s in _HTTP}) or ["ANY"]
    if _string(n).lower() in _HTTP:
        return [_string(n).upper()]
    return [fallback if n is None else "ANY"]


def _assignments(body):
    for stmt in body:
        if isinstance(stmt, (ast.Assign, ast.AnnAssign)):
            for target in (stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]):
                if isinstance(target, ast.Name):
                    yield target.id, stmt.value, stmt


def _sig(node):
    a = node.args
    args = [p.arg for p in a.posonlyargs + a.args]
    if a.vararg:
        args.append("*" + a.vararg.arg)
    args.extend(p.arg for p in a.kwonlyargs)
    if a.kwarg:
        args.append("**" + a.kwarg.arg)
    result = _ref(node.returns)
    return ("async " if isinstance(node, ast.AsyncFunctionDef) else "") + node.name + "(" + ", ".join(args) + ")" + (" -> " + result if result else "")


class _Inventory(ast.NodeVisitor):
    def __init__(self, path, tree):
        self.rows = []
        self.stack = []
        self.alias = {}
        self.prefix = {}
        self.mount = {}
        self.clients = set()
        self.tests = bool(re.search(r"(?:^|/)(?:tests?/|test_[^/]+\.py$|[^/]*_test\.py$)", path.replace("\\", "/")))
        # Gather simple aliases and same-file mounts before visiting endpoints.
        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                for a in node.names:
                    source = ((node.module or "") + "." if isinstance(node, ast.ImportFrom) else "") + a.name
                    self.alias[a.asname or a.name.split(".")[0]] = source if a.asname or isinstance(node, ast.ImportFrom) else a.name.split(".")[0]
        for name, value, stmt in _assignments(tree.body):
            if not isinstance(value, ast.Call):
                continue
            sym = self.resolve(value.func)
            ctor = sym.split(".")[-1]
            if ctor in {"Flask", "FastAPI", "APIRouter", "Blueprint", "Router", "Starlette"}:
                self.prefix[name] = _path(_kw(value, "prefix") or _kw(value, "url_prefix"))
            if ctor in {"AsyncClient", "Client", "ClientSession", "Session", "PoolManager"} and sym.split(".")[0] in _CLIENTS:
                self.clients.add(name)
        for stmt in tree.body:
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
                call = stmt.value
                method = _ref(call.func).split(".")[-1]
                if method in {"include_router", "register_blueprint"}:
                    var = _ref(_kw(call, "router" if method == "include_router" else "blueprint", 0))
                    p = _kw(call, "prefix" if method == "include_router" else "url_prefix")
                    if var:
                        parent = _ref(call.func).rpartition(".")[0]
                        self.mount.setdefault(var, []).append((parent, _path(p), method == "register_blueprint" and p is not None))
                        self.add("dependency", var, call, "路由挂载 " + (_path(p) or "/"))

    def routes(self, router, path):
        """Resolve local nested mounts only, with a bound on fan-out and depth."""
        pending = [(router, path, frozenset())]
        visited = set()
        budget = 128
        while pending and budget > 0:
            budget -= 1
            name, tail, parents = pending.pop()
            prefix = self.prefix.get(name, "")
            key = (name, tail)
            if key in visited:
                continue
            visited.add(key)
            if name in parents or len(parents) > 12:
                yield _join("{dynamic}", tail)
            elif name in self.mount:
                for parent, mount, override in self.mount[name][:64]:
                    pending.append((parent, _join(mount, "" if override else prefix, tail), parents | {name}))
            else:
                yield _join(prefix, tail)
        if pending:
            yield _join("{dynamic}", path)

    def resolve(self, node):
        name = _ref(node)
        head, dot, rest = name.partition(".")
        return self.alias.get(head, head) + dot + rest

    def add(self, kind, name, n, detail="", owner=None, **extra):
        if name:
            self.rows.append(dict(kind=kind, name=name[:240], line=n.lineno,
                                  owner=(".".join(self.stack) if owner is None else owner)[:240],
                                  detail=detail[:380], **extra))

    def endpoint(self, n, name, verb, route, label, owner=None):
        self.add("endpoint", name, n, label + " · " + verb + " " + route, owner=owner, verb=verb, route=route)

    def visit_If(self, n):
        test = n.test
        if isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], ast.Eq):
            left, right = test.left, test.comparators[0]
            if any(_ref(a) == "__name__" and _string(b) == "__main__"
                   for a, b in ((left, right), (right, left))):
                self.stack.append("__main__")
                self.add("job", "__main__", n, "脚本执行入口")
                for stmt in n.body:
                    self.visit(stmt)
                self.stack.pop()
                for stmt in n.orelse:
                    self.visit(stmt)
                return
        self.generic_visit(n)

    def visit_Import(self, n):
        for a in n.names:
            self.add("dependency", a.name, n, "模块导入")

    def visit_ImportFrom(self, n):
        self.add("dependency", "." * n.level + (n.module or ""), n, "模块导入")

    def visit_ClassDef(self, n):
        bases = [b for b in map(_ref, n.bases) if b]
        self.stack.append(n.name)
        self.add("type", n.name, n, "类定义", bases=bases)
        attrs = list(_assignments(n.body))
        django = any(self.resolve(b).endswith(".Model") or _ref(b) == "Model" for b in n.bases)
        tables = [(a, v, s) for a, v, s in attrs if a == "__tablename__"]
        for child in n.body:
            if isinstance(child, ast.ClassDef) and child.name == "Meta":
                tables.extend((a, v, s) for a, v, s in _assignments(child.body) if a == "db_table")
        for a, v, s in tables:
            if _literal_id(v):
                self.add("table", _literal_id(v), s, "ORM 映射 " + a)
        if django and not tables:
            self.add("table", n.name, n, "Django 逻辑模型，物理表名待查迁移")
        for name, val, stmt in attrs:
            if isinstance(val, ast.Call):
                typ = self.resolve(val.func).split(".")[-1]
                if typ in {"Column", "mapped_column", "ForeignKey", "OneToOneField", "ManyToManyField", "relationship"} or (typ.endswith("Field") and (django or tables)):
                    self.column(name, val, typ)
            elif isinstance(stmt, ast.AnnAssign) and _ref(stmt.annotation).split(".")[-1] == "Mapped":
                self.add("field", name, stmt, "SQLAlchemy Mapped 类型声明")
        self.generic_visit(n)
        self.stack.pop()

    def column(self, name, n, typ):
        details = [typ]
        if typ in {"mapped_column", "Column"}:
            for arg in n.args:
                ref = _ref(arg)
                if ref:
                    details.append(ref)
                if isinstance(arg, ast.Call) and self.resolve(arg.func).split(".")[-1] == "ForeignKey":
                    target = _literal_id(_kw(arg, "column", 0))
                    if target:
                        details.append("关联 " + target)
            column = _literal_id(_kw(n, "name", 0))
            if column and column != name:
                details.append("列 " + column)
        elif typ in {"ForeignKey", "OneToOneField", "ManyToManyField", "relationship"}:
            target = _kw(n, "to", 0)
            if _ref(target) or _literal_id(target):
                details.append("关联 " + (_ref(target) or _literal_id(target)))
        for key in ("primary_key", "nullable", "null", "unique", "index", "db_index", "max_length"):
            flag = _kw(n, key)
            if isinstance(flag, ast.Constant) and (isinstance(flag.value, bool) or
                    (key == "max_length" and isinstance(flag.value, int) and 0 <= flag.value <= 2**31)):
                details.append(f"{key}={flag.value}")
        self.add("field", name, n, " ".join(details))

    def visit_FunctionDef(self, n):
        test = n.name.startswith("test_") or self.tests and n.name.startswith("test")
        self.stack.append(n.name)
        self.add("test" if test else "method", n.name, n, _sig(n))
        for deco in n.decorator_list:
            sym = self.resolve(deco)
            raw = _ref(deco)
            router, _, method = raw.rpartition(".")
            last = sym.split(".")[-1]
            if method in _HTTP | {"route", "api_route", "websocket"} and router and isinstance(deco, ast.Call):
                param = _kw(deco, "rule" if method == "route" else "path", 0)
                verb = method.upper() if method in _HTTP else "WS" if method == "websocket" else "GET"
                for route in self.routes(router, _path(param)):
                    for v in _methods(_kw(deco, "methods"), verb):
                        self.endpoint(deco, n.name, v, route, "路由装饰器")
            elif last in {"shared_task", "task", "periodic_task", "scheduled_job", "cron", "periodic", "on_after_configure"}:
                self.add("job", n.name, deco, "任务装饰器 " + raw)
            elif last in {"command", "group"}:
                self.add("job", n.name, deco, "命令行入口候选 " + raw)
            elif last in {"receiver", "consumer", "subscriber", "listener", "on_event", "on_message"}:
                self.add("event", n.name, deco, "事件装饰器 " + raw)
            if not isinstance(deco, ast.Call) and last in _RULE:
                self.add("dfx", raw, deco, _RULE[last])
            if isinstance(deco, ast.Call):
                self.visit_Call(deco, decorator=True)
        # Decorators and default values run when the function is defined.
        # Don't turn that activity into spurious runtime call-graph edges.
        for stmt in n.body:
            self.visit(stmt)
        self.stack.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Raise(self, n):
        sym = _ref(n.exc)
        code = _kw(n.exc, "status_code", 0)
        detail = "抛出异常"
        if isinstance(code, ast.Constant) and isinstance(code.value, int) and 100 <= code.value <= 599 and sym.endswith(("HTTPException", "HTTPError")):
            detail += " HTTP " + str(code.value)
        self.add("exception", sym or "raise", n, detail)
        self.generic_visit(n)

    def visit_ExceptHandler(self, n):
        for e in n.type.elts if isinstance(n.type, ast.Tuple) else [n.type]:
            self.add("exception", _ref(e) or "except", n, "捕获异常")
        self.generic_visit(n)

    def visit_Call(self, n, decorator=False):
        sym = self.resolve(n.func)
        raw = _ref(n.func)
        root = sym.split(".")[0]
        final = sym.split(".")[-1]
        if final in {"path", "re_path", "url"} and ("django" in sym or final == "re_path" or len(n.args) >= 2 and final == "path"):
            target = _kw(n, "view", 1)
            view = _ref(target)
            if view.endswith("include"):
                self.add("dependency", _literal_id(_kw(target, "arg", 0)) or "include", n, "Django 路由挂载 " + _path(_kw(n, "route", 0)))
            elif view:
                self.endpoint(n, view, "ANY", _join(_path(_kw(n, "route", 0))), "Django 路由", owner=view)
        elif final in {"add_url_rule", "add_api_route", "add_route"}:
            target = _kw(n, "view_func", 2) if final == "add_url_rule" else _kw(n, "endpoint", 1)
            route = _path(_kw(n, "rule" if final == "add_url_rule" else "path", 0))
            for path in self.routes(raw.rpartition(".")[0], route):
                for v in _methods(_kw(n, "methods"), "GET"):
                    self.endpoint(n, _ref(target) or "dynamic", v, path, "动态注册路由", owner=_ref(target))
        elif not decorator and final in _HTTP | {"request", "urlopen"} and (root in _CLIENTS or root in self.clients or raw.rpartition(".")[0].split(".")[-1] in {"session", "client", "http_client"}):
            url = _kw(n, "url", 1 if final == "request" else 0)
            if final == "request":
                verb = _methods(_kw(n, "method", 0))[0]
            else:
                verb = final.upper() if final in _HTTP else "ANY"
            route = _path(url) or "/"
            self.add("external", raw, n, "HTTP 调用候选 " + verb + " " + route, verb=verb, route=route)
        elif final == "Table" and _literal_id(_kw(n, "name", 0)):
            table = _literal_id(_kw(n, "name", 0))
            self.add("table", table, n, "表声明候选")
            self.stack.append(table)
            for arg in n.args:
                if isinstance(arg, ast.Call) and self.resolve(arg.func).split(".")[-1] == "Column":
                    self.column(_literal_id(_kw(arg, "name", 0)), arg, "Column")
            self.stack.pop()
        elif final in {"add_job", "add_periodic_task", "run_pending", "apply_async", "send_task", "delay"}:
            self.add("job", raw, n, "调度或异步任务提交")
        elif final in {"publish", "subscribe", "basic_publish", "basic_consume", "consume"}:
            self.add("event", raw, n, "消息收发候选")
        elif final in {"exception_handler", "errorhandler", "register_error_handler"}:
            self.add("exception", _ref(_kw(n, "exc_class_or_status_code", 0)) or raw, n, "异常映射")
        if final in _RULE:
            self.add("dfx", raw, n, _RULE[final])
        if final in {"exception", "info", "warning", "error", "critical", "debug"} and any("log" in p.lower() for p in raw.split(".")[:-1]):
            self.add("dfx", raw, n, "诊断日志")
        for key, title in (("timeout", "显式超时参数"), ("max_retries", "重试上限参数"), ("autoretry_for", "自动重试声明")):
            val = _kw(n, key)
            if val is not None:
                if isinstance(val, ast.Constant) and val.value is None:
                    title += "为 None，需核对语义"
                self.add("dfx", raw, n, title)
        if final in {"execute", "executemany", "executescript", "text", "read_sql", "read_sql_query", "raw"}:
            sql = _string(_kw(n, "sql", 0))[:65536]
            if re.match(r"(?i)^\s*(?:SELECT|INSERT|DELETE|UPDATE|WITH|REPLACE)\b", sql):
                sql = re.sub(r"/\*[\s\S]*?\*/|--[^\n]*|'(?:''|[^'])*'", " ", sql)
                for match in re.finditer(r'(?i)\b(FROM|JOIN|INTO|UPDATE)\s+[`"]?([\w$]+(?:\.[\w$]+)?)\b', sql):
                    self.add("table", match[2], n, "SQL 表引用候选 · " + match[1].upper())
        if decorator:
            return
        if self.stack and raw and raw not in {"str", "int", "dict", "tuple", "list", "set", "len", "bool", "range", "print", "isinstance", "super"}:
            self.add("call", raw, n, "调用候选")
        self.generic_visit(n)


def scan(path: str, text: str) -> list[dict]:
    """Scan one source file. SyntaxError is intentionally passed to the caller."""
    tree = ast.parse(text, filename=path)
    inventory = _Inventory(path, tree)
    inventory.visit(tree)
    return sorted(inventory.rows, key=lambda r: (r["line"], r["kind"], r["name"]))
