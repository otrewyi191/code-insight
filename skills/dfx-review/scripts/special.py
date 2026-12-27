"""静态专项补证。无网络、无工程导入，输入只在内存使用，输出不复制取值。"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


UNKNOWN = "证据不足，待确认"
DIM = {"globalization": ("DFX-I18N-", "DFX-TIME-"),
       "ipv6": ("DFX-IP-",), "upgrade": ("DFX-UP-",)}
CONFIG = (".properties", ".yaml", ".yml", ".ini", ".cfg", ".conf", ".json", ".toml")
UI = (".html", ".vue", ".jsx", ".tsx", ".js", ".ts", ".xhtml", ".jsp")
SKIP = re.compile(r"(?:^|/)(?:tests?|testdata|fixtures?|vendor|generated|node_modules|third.party)(?:/|$)|(?:Test\.java|_test\.py)$|(?:^|/)test_[^/]*\.py$", re.I)


def address(value, *, mapped_equal=False):
    """Parse a single isolated fixture or in-memory literal. Never write this raw object to a report."""
    v = value.strip()
    if not v or re.search(r"\s", v):
        raise ValueError("空地址或包含空白")
    kind, port, scheme = "host", None, None
    if "://" in v:
        url = urlsplit(v)
        if not url.scheme or not url.hostname or url.netloc.endswith(":"):
            raise ValueError("URL 缺少协议、主机或端口")
        host = url.netloc.rsplit("@", 1)[-1]
        if host.startswith("["):
            if not re.fullmatch(r"\[[^\[\]]+\](?::[0-9]+)?", host):
                raise ValueError("URL 方括号不匹配")
            v = host.split("]", 1)[0][1:].replace("%25", "%", 1)
            if ":" not in v:
                raise ValueError("方括号只用于 IPv6 字面量")
        else:
            v = url.hostname
        kind, port, scheme = "url", url.port, url.scheme
    elif "/" in v:
        net = ipaddress.ip_network(v, strict=False)
        return dict(kind="cidr", family=net.version, network=str(net), prefix=net.prefixlen)
    elif v.startswith("[") or v.count(":") == 1:
        match = re.fullmatch(r"(?:\[([^\[\]]+)\]|([^:\[\]]+)):(\d+)", v)
        if not match or (match[1] and ":" not in match[1]):
            raise ValueError("端点格式不匹配")
        v, port, kind = match[1] or match[2], int(match[3]), "endpoint"
    if port is not None and not (0 <= port <= 65535):
        raise ValueError("端口超出范围")
    v, sep, zone = v.partition("%")
    if sep and not re.fullmatch(r"[A-Za-z0-9_.-]+", zone):
        raise ValueError("作用域不明确")
    try:
        ip = ipaddress.ip_address(v)
    except ValueError:
        if sep or re.fullmatch(r"[\d.]+", v) or len(v) > 254 or not all(
                re.fullmatch(r"[a-zA-Z0-9](?:[-a-zA-Z0-9]{0,61}[a-zA-Z0-9])?", label)
                for label in v.rstrip(".").split(".")):
            raise ValueError("无法辨认的主机") from None
        return dict(kind="domain" if kind == "host" else kind, family="dns",
                    host=v.lower(), port=port, scheme=scheme)
    if zone and ip.version != 6:
        raise ValueError("非 IPv6 地址不能附加作用域")
    mapped = getattr(ip, "ipv4_mapped", None)
    return dict(kind="ip" if kind == "host" else kind, family=ip.version, host=str(ip),
                comparison=str(mapped if mapped_equal and mapped else ip), zone=zone or None,
                port=port, scheme=scheme, mapped=bool(mapped), loopback=ip.is_loopback,
                unspecified=ip.is_unspecified, link_local=ip.is_link_local)


def endpoint_key(value, *, mapped_equal=False):
    obj = address(value, mapped_equal=mapped_equal)
    if obj["kind"] in ("cidr", "url"):
        raise ValueError("网络或 URI 需要独立的等价策略")
    return obj.get("comparison", obj["host"]), obj.get("zone"), obj.get("port")


def connection(form, value):
    """Check the host portion only. This is not a shell parser and never runs a client."""
    try:
        if form in ("ssh-direct", "host-argument"):
            host = value.rsplit("@", 1)[-1] if form == "ssh-direct" else value
            return address(host)["kind"] in {"ip", "domain"}
        if form == "uri":
            return address(value)["kind"] == "url"
        if form == "endpoint":
            return address(value)["kind"] == "endpoint"
        if form in ("scp-path", "sftp-path"):
            m = re.fullmatch(r"(?:[^@:\s]+@)?(?:\[([^\[\]]+)\]|([^:\[\]]+)):(.*)", value)
            if not m:
                return False
            if m[1]:
                return address(m[1]).get("family") == 6
            if ":" in m[3]:
                return None  # ambiguous host vs path, depends on caller
            return address(m[2])["kind"] in {"domain", "ip"}
    except (ValueError, OverflowError):
        return False
    raise ValueError("未知调用约定")


def civil_time(naive, zone):
    """Classify wall times by UTC round-trip. A missing tzdb is observable on Windows."""
    if naive.tzinfo is not None:
        raise ValueError("需要业务本地日期时间")
    try:
        local = ZoneInfo(zone)
    except (ValueError, ZoneInfoNotFoundError):
        return dict(state="unknown", reason="离线时区材料不足")
    utc = timezone.utc
    valid = set()
    for fold in (0, 1):
        instant = naive.replace(fold=fold, tzinfo=local).astimezone(utc)
        if instant.astimezone(local).replace(tzinfo=None) == naive:
            valid.add(instant)
    midnight = datetime.combine(naive.date(), datetime.min.time(), local)
    end = midnight + timedelta(days=1)
    return dict(state=("gap", "normal", "fold")[len(valid)], occurrences=len(valid),
                day_hours=(end.astimezone(utc)-midnight.astimezone(utc)).total_seconds()/3600)


def _hash(*args):
    return hashlib.sha256(json.dumps(args, ensure_ascii=True).encode()).hexdigest()[:12]


def _keys(text, path):
    """Yield config key to (line, value) in memory. Never emit values to a report."""
    if path.lower().endswith(".json"):
        try:
            parsed = json.loads(text)
        except (ValueError, RecursionError):
            return {}
        result = {}
        stack = [("", parsed)]
        while stack:
            parent, item = stack.pop()
            if isinstance(item, dict):
                for name, val in item.items():
                    key = (parent + "." + name).lstrip(".")
                    if isinstance(val, dict):
                        stack.append((key, val))
                    elif not isinstance(val, list):
                        result[key] = (1, str(val))  # file-level for JSON
        return result
    keys = {}
    levels = []
    yaml = path.lower().endswith((".yml", ".yaml"))
    for i, line in enumerate(text.splitlines(), 1):
        if line.strip() == "---":
            levels = []
        m = re.match(r"^(\s*)['\x22]?([A-Za-z0-9_.-]+)['\x22]?\s*[:=]\s*(.*)$", line)
        if not m:
            continue
        while levels and levels[-1][0] >= len(m[1]):
            levels.pop()
        if yaml and not m[3].split("#", 1)[0].strip():
            levels.append((len(m[1]), m[2]))
            continue
        key = ".".join([k for _, k in levels] + [m[2]])
        keys[key] = i, m[3].strip()
    return keys


def _locale(path):
    """Pair explicit en/zh resource filenames or directories within one package."""
    if not path.lower().endswith((".properties", ".json", ".yaml", ".yml")):
        return None
    m = re.search(r"(?:^|[/_.-])(en|zh)(?:[_-](?:GB|US|CN|TW|HK|Hans|Hant))?(?=[./])", path, re.I)
    if not m:
        return None
    return path[:m.start(1)] + "*" + path[m.end():], m[1].lower()


def _slots(value):
    # Keep names and explicit indices, and track unnumbered printf sequence by position.
    slots = re.findall(r"(?<!\{)\{([\w.-]+)(?:,[^{}]*)?\}(?!\})|"
                       r"%(?:(?:\(([\w.-]+)\))|(\d+\$))?[-+\d.]*([sdif])",
                       value.replace("%%", ""))
    return sorted((a, b or c or (str(i) if d else ""), d) for i, (a, b, c, d) in enumerate(slots))


def _esc(value):
    return str(value).replace("&", "&amp;").replace("|", "&#124;").replace("\n", " ").replace(
        "\r", " ").replace("<", "&lt;").replace(">", "&gt;").replace("[", "&#91;").replace(chr(96), "&#96;")


IP_SITES = (
    ("001", r"\.split\s*\(\s*['\x22]:['\x22]", "按冒号拆分，复核未压缩及压缩 IPv6 端点"),
    ("001", r"(?:host|ip|address|addr)\w*.{0,80}(?:lower(?:case)?\(|equalsIgnoreCase|==|\.equals\(|compareTo\()", "出现文本比较或大小写处理，核对二进制地址值、Zone ID 与映射策略"),
    ("001", r"\b(?:ip_address|ip_network|IPv6Address|InetAddress|Inet6Address|InetAddresses|ip_interface)\b", "存在结构化地址解析，核对地址、网络前缀和连接端点是否独立比较"),
    ("002", r"(?:host|addr|ip)\w*\s+(?:varchar|char|nvarchar|binary|varbinary)\s*\(\s*\d+\s*\)|(?:cache|map|set|key)\w*[\[(].{0,80}(?:host|addr|ip)\b", "存在存储或键构造，检查容量、唯一性、缓存键及 IPv4 历史数据"),
    ("003", r"\b(?:ssh|sftp|scp|ftp|socket|connect|bind|listen|urlopen|create_connection|requests\.(?:get|post)|new\s+URL)\b|(?:https?|ssh|sftp|ftp)://", "存在连接或监听，按客户端参数约定核对端口、作用域、DNS、双栈回退"),
)
TIME_SITES = (
    (r"\b(?:ZoneId|ZonedDateTime|ZoneInfo|TimeZone|time_zone|site_?zone|site_?time_?zone|tzinfo|timezone|pytz|zone)\b", "发现时区来源，确认是否按站点加载及转换"),
    (r"scheduled|crontab|cron\s*=|schedule\.every|periodic_task|add_job|localdatetime|datetime\.now|\btoday\(", "发现本地时间或周期调度，核实缺失或重复时刻采用的跳过、顺延和去重策略"),
    (r"(?:\b(?:86400|86400000)\b|[Hh]ours?\s*[(=]\s*24|utc(?:now)?\b|epoch(?:milli|second)|[Mm]illis\()", "核对时间点、秒和毫秒、固定时长与本地自然日的边界，含月末和闰日"),
)
UPGRADE = [
    ("全新安装", "schema", "从空库核对建表、初始值、索引及默认配置"),
    ("相邻版本升级", "migration", "从有旧数据的最近发行版升级，检查非空字段、默认值、初始化及回填"),
    ("跨版本升级", "migration", "逐个核对支持的起始版本与迁移顺序，补查遗漏脚本和前置条件"),
    ("大数据量", "migration", "核对索引创建、表锁、批次、资源上限、暂停续跑和变更窗口"),
    ("历史配置缺失", "config", "分别核对缺键、旧键、重复键、自定义值、环境覆盖及配置优先级"),
    ("新旧版本混合运行", "contract", "核对旧读新写、新读旧写、枚举与消息字段及生产消费顺序"),
    ("升级中断", "migration", "核对部分成功后的重入、去重、断点和再次执行顺序"),
    ("失败恢复", "rollback", "核对一致性恢复点、备份、补偿、恢复验证与重试限制"),
    ("版本回退", "rollback", "核对旧实例读取新数据、恢复配置、不可逆迁移和禁止回退条件"),
    ("界面与用户习惯", "ui", "核对菜单、权限、个性化配置、收藏旧链接及引导方式，复走历史流程"),
]


def _connection_observations(line):
    if re.search(r"\b(?:ssh|scp|sftp)\s+[^-]", line, re.I):
        m = re.search(r"""\b(ssh|scp|sftp)\s+([^\s'"\x60;]+)""", line, re.I)
        if m and ":" in m[2]:
            form = "uri" if "://" in m[2] else (
                "ssh-direct" if m[1].lower() == "ssh" else m[1].lower()+"-path")
            yield form, connection(form, m[2])
    else:
        for v in re.findall(r"""(?:https?|ftp|ssh|sftp)://[^\s'"\x60;,)]+""", line, re.I):
            if v.count(":") >= 3:
                yield "uri", connection("uri", v)
    for v in re.findall(r"""(?:connect|host|bind|listen)\s*[(=]\s*['"]([0-9a-f:.%\[\]_-]+)['"]""", line, re.I):
        if v.count(":") >= 2:
            yield "host-argument", connection("host-argument", v)


class _Scan:
    def __init__(self, ctx, dimensions):
        self.ctx = ctx
        self.dims = set(DIM if dimensions is None else dimensions) & set(DIM)
        self.files = ctx.get("after") or {}
        self.old = ctx.get("before") or {}
        self.released = ctx.get("released") or {}
        self.evidence = {}
        self.rows = []
        self.links = defaultdict(list)
        self.seen = set()
        self.extra = {}
        self.focus = [c for c in ctx.get("changes", []) if not c.get("excluded") and c.get("kind") != "format" and
                      not SKIP.search(c["path"]) and (c.get("kind") != "rename" or c.get("added") or c.get("removed"))]

    def ev(self, path, line=1, side="target", key=""):
        version = self.ctx.get(side) or side
        if side == "target" and self.ctx.get("source") in ("WORKTREE", "INDEX"):
            version = self.ctx["source"] + "@" + str(self.ctx.get("snapshot") or "")[:12]
        # A key is only a locator. Mask dynamic or unusually long identifiers.
        if key and (not re.fullmatch(r"[A-Za-z_][\w.-]{0,63}", key) or re.search(
                r"(?:password|secret|token|private|passwd|credential|api.?key|\d{8}|[A-Za-z0-9_-]{36,})", key, re.I)):
            key = "受保护键"
        repo = self.ctx.get("repo", "repo")
        eid = f"{repo}-EX-{_hash(path, line, side, version, key)}"
        self.evidence[eid] = dict(id=eid, path=path, line=line, version=version,
                                  side=side, config_key=key, symbol="", repo=repo)
        return eid

    def add(self, change, rule, note, ids, *, status=UNKNOWN, section=None):
        rule = "DFX-" + rule
        location = self.evidence[ids[0]]
        rowid = (rule, tuple(ids), note)
        if rowid in self.seen:
            return
        self.seen.add(rowid)
        self.rows.append(dict(rule_id=rule, path=location["path"], line=location["line"],
                              change_ids=[change.get("id", "")], status=status, observed_control=note,
                              evidence_ids=list(dict.fromkeys(ids))))
        if section:
            self.links[section].extend(ids)

    def changed(self, c):
        for side, field, files, path in (("target", "added", self.files, c["path"]),
                                        ("base", "removed", self.old, c.get("old_path") or c["path"])):
            selected = set(c.get(field, ()))
            whole = not selected and not self.ctx.get("symbol") and c["kind"] in (("add", "snapshot") if side == "target" else ("delete",))
            if not whole and not selected:
                continue
            for n, line in enumerate(files.get(path, "").splitlines(), 1):
                if not whole and n not in selected:
                    continue
                if line.strip() and not line.lstrip().startswith(("#", "//", "/*", "*", "--", "<!--")):
                    yield side, path, n, line

    def global_resources(self):
        changed = {c["path"]: c for c in self.focus if _locale(c["path"])}
        if not changed:
            return
        bundles = defaultdict(lambda: defaultdict(list))
        for path in sorted(set(self.files) | set(changed)):
            lang = _locale(path)
            if lang and not SKIP.search(path):
                bundles[lang[0]][lang[1]].append(path)
        for pair in bundles.values():
            relevant = [p for paths in pair.values() for p in paths if p in changed]
            if not relevant:
                continue
            c = changed[relevant[0]]
            if any(len(pair[lang]) != 1 for lang in ("en", "zh")):
                path = relevant[0]
                side = "target" if path in self.files else "base"
                self.add(c, "I18N-001", "缺少唯一中英文配对文件，核对默认资源、区域变体及回退顺序",
                         [self.ev(path, 1, side)])
                continue
            en, zh = pair["en"][0], pair["zh"][0]
            e, z = (_keys(self.files.get(p, ""), p) for p in (en, zh))
            old_names = {p: (changed.get(p, {}).get("old_path") or p) for p in (en, zh)}
            baseline = {p: _keys(self.old.get(origin, ""), origin) for p, origin in old_names.items()}
            touched = set()
            for path in relevant:
                c = changed[path]
                current = e if path == en else z
                old = baseline[path]
                if c["kind"] == "snapshot":
                    touched.update(set(e) | set(z))
                else:
                    touched.update(key for key in set(old) | set(current)
                                   if old.get(key, (0, None))[1] != current.get(key, (0, None))[1])
            if not touched:
                continue
            matched = []
            c = changed[relevant[0]]
            paired = (en, zh)
            for key in sorted(touched):
                if all(key in baseline[p] for p in paired):
                    old_refs = [self.ev(old_names[p], baseline[p][key][0], "base", key)
                                for p in sorted(paired, key=lambda p: p not in changed)]
                    if _slots(baseline[en][key][1]) != _slots(baseline[zh][key][1]):
                        self.add(c, "I18N-001", "旧版中英文资源的显式占位符不一致，复核新旧语义", old_refs,
                                 status="未满足" if all(p.endswith((".properties", ".json")) for p in paired) else UNKNOWN)
                    else:
                        self.add(c, "I18N-001", "旧版两种语言可解析占位符对应，加载及回退待核实", old_refs)
                if key not in e and key not in z:
                    for p in relevant:
                        old_path = changed[p].get("old_path") or p
                        old = baseline[p]
                        if key in old:
                            self.add(changed[p], "I18N-001", "旧资源键被删除，核对调用处版本和回退语言",
                                     [self.ev(old_path, old[key][0], "base", key)])
                            break
                    continue
                ids = []
                for path, table in sorted(((en, e), (zh, z)), key=lambda pair: pair[0] not in changed):
                    if path in self.files:
                        ids.append(self.ev(path, table.get(key, (1,))[0], "target", key if key in table else ""))
                    elif path in self.old:
                        ids.append(self.ev(path, 1, "base"))
                if key not in e or key not in z:
                    self.add(c, "I18N-001", ("英文" if key not in e else "中文") +
                             "配对文件未解析到同名资源键，待核对导入与回退语言", ids)
                elif _slots(e[key][1]) != _slots(z[key][1]):
                    self.add(c, "I18N-001", "所选中英文资源的显式占位符不一致，核实格式化器及参数绑定", ids,
                             status="未满足" if all(p.endswith((".properties", ".json")) for p in (en, zh)) else UNKNOWN)
                else:
                    matched.append(ids)
            if matched:
                self.add(c, "I18N-001", f"{len(matched)} 组资源键与可解析占位符对应，加载及回退待核实",
                         [i for group in matched for i in group])

    def site(self, c, side, path, n, line):
        prefix = "旧版命中，核实替代实现。" if side == "base" else ""
        if "ipv6" in self.dims:
            m = re.match(r"""^\s*[A-Za-z0-9._-]*(?:host|addr(?:ess)?|ip|url|uri|endpoint|bind|cidr)\s*[:=]\s*['"]?([^\s'"]+)""", line, re.I)
            if m and path.lower().endswith(CONFIG):
                try:
                    literal = address(m[1])
                except ValueError:
                    literal = None
                if literal:
                    kind = dict(ip="纯地址", endpoint="带端口端点", domain="域名", url="URI", cidr="网络前缀")
                    attributes = "、".join(s for k, s in [("zone", "带作用域"), ("loopback", "回环"),
                                         ("unspecified", "未指定"), ("mapped", "映射形式")] if literal.get(k))
                    family = {"dns": "DNS", 4: "IPv4", 6: "IPv6"}[literal["family"]]
                    note = family + " " + kind[literal["kind"]] + ("，" + attributes if attributes else "")
                    self.add(c, "IP-001", prefix + note + "。核对输入契约及比较规则", [self.ev(path, n, side)])
            for number, expr, note in IP_SITES:
                if re.search(expr, line, re.I):
                    self.add(c, "IP-" + number, prefix+note, [self.ev(path, n, side)])
            for form, ok in _connection_observations(line):
                hint = {True: "局部字面量符合该形式", False: "主机或端口形式不匹配，复核字段契约",
                        None: "主机和路径分界待核实"}[ok]
                self.add(c, "IP-003", prefix+form+" · "+hint+"，核对执行客户端及双栈选择", [self.ev(path, n, side)])
        if "globalization" in self.dims:
            for expr, note in TIME_SITES:
                if re.search(expr, line, re.I):
                    self.add(c, "TIME-003", prefix+note, [self.ev(path, n, side)])
            if re.search(r"\b(?:encoding|charset|UTF-?8|getBytes|decode|encode|FileReader|open|Locale|NumberFormat|Collator)\b", line, re.I):
                self.add(c, "I18N-002", prefix+"文件编码或地区格式线索，核实字符与字节限制、默认编码、大小写和数字格式",
                         [self.ev(path, n, side)])
        if "upgrade" in self.dims:
            low = path.lower()
            is_sql = low.endswith(".sql") or re.search(r"migration|changelog|liquibase|alembic", low)
            if is_sql:
                if re.search(r"\b(?:CREATE\s+(?:TABLE|(?:UNIQUE\s+)?INDEX)|createTable|create_table)\b", line, re.I):
                    self.add(c, "UP-001", prefix+"建表或建索引线索，需独立确认新装脚本和存量升级路径",
                             [self.ev(path, n, side)], section="schema")
                if re.search(r"\b(?:alter|constraint|rename|alter_column|add_column|addColumn|update|insert|not\s+null|default|backfill|drop|unique)\b", line, re.I):
                    note = "历史表字段或约束变化，复核执行顺序、重复执行和大表锁影响"
                    if re.search(r"not\s+null", line, re.I):
                        note = "非空约束，检查存量空值、默认值、回填顺序及写入兼容"
                    elif re.search(r"\b(?:update|insert|backfill)\b", line, re.I):
                        note = "数据写入线索，核对实际回填范围、并发和重试幂等"
                    self.add(c, "UP-001", prefix+note, [self.ev(path, n, side)], section="migration")
                if re.search(r"\b(?:DROP|TRUNCATE|DELETE|downgrade|rollback)\b", line, re.I):
                    self.add(c, "UP-005", prefix+"删除或回退线索，复核数据是否可恢复及旧程序可读性",
                             [self.ev(path, n, side)], section="rollback")
            if low.endswith(UI) and re.search(r"menu|button|router|path|href|label|permission|route|title|nav", line, re.I):
                self.add(c, "UP-004", prefix+"前端入口、标签或权限变动，核对旧收藏、个人偏好及菜单迁移",
                         [self.ev(path, n, side)], section="ui")
            if re.search(r"(?:@\w*Mapping\b|@(?:app|router)\.|@KafkaListener|\b(?:rpc|message|enum|serialVersionUID)\b)", line, re.I) or low.endswith((".proto", ".avsc")):
                self.add(c, "UP-003", prefix+"接口或数据契约线索，核对升级时新旧实例双向读写、字段和枚举兼容",
                         [self.ev(path, n, side)], section="contract")

    def config(self, c):
        path = c["path"]
        if not path.lower().endswith(CONFIG) or _locale(path):
            return
        known = bool(self.ctx.get("release"))
        source = self.released if known else self.old
        side = "release" if known else "base"
        origin = c.get("old_path") or path
        before, after = _keys(source.get(origin, ""), origin), _keys(self.files.get(path, ""), path)
        add, remove = set(c.get("added", [])), set(c.get("removed", []))
        for key in sorted(set(before) | set(after)):
            if before.get(key, (0, None))[1] == after.get(key, (0, None))[1]:
                continue
            if c["kind"] not in {"snapshot", "add", "delete"} and not path.endswith(".json"):
                if after.get(key, (0,))[0] not in add and before.get(key, (0,))[0] not in remove:
                    continue
            ids = []
            if key in after:
                ids.append(self.ev(path, after[key][0], "target", key))
            if key in before:
                ids.append(self.ev(origin, before[key][0], side, key))
            if key not in before:
                note = ("发布版同文件未检出该键" if known else "目标配置键，旧发布材料缺失") + "，检查缺省行为和自定义值继承"
            elif key not in after:
                note = "旧配置键在目标文件缺失，核对重命名映射及回退"
            else:
                note = "同名配置声明值变化，复核配置源优先级及用户自定义值保留"
            self.add(c, "UP-002", note, ids, section="config")

    def matrix(self):
        rows = []
        release_files = self.released if self.ctx.get("release") else {}
        hints = {"schema": r"(?:schema|init|install|create).*\.sql$",
                 "migration": r"(?:migrat|changelog|alembic|(?:^|/)v\d+.*\.sql$)",
                 "config": r"(?:application|settings|config).*\.(?:ya?ml|properties|ini|json|toml)$",
                 "contract": r"\.(?:proto|avsc)$|(?:controller|openapi|swagger|routes?).*\.",
                 "rollback": r"(?:rollback|down\.sql|downgrade|undo|/u\d+.*\.sql$)",
                 "ui": r"\.(?:vue|jsx?|tsx?|x?html|jsp)$"}
        for scene, group, check in UPGRADE:
            ids = list(dict.fromkeys(self.links[group]))
            count = len(ids)
            for side, files in (("release", release_files), ("target", self.files)):
                examples = [p for p in sorted(files) if p.lower().endswith(UI) and group == "ui" or
                            (group != "ui" and re.search(hints[group], p, re.I))]
                samples = [p for p in examples if not SKIP.search(p) and files[p].strip()][:2]
                ids.extend(self.ev(p, 1, side) for p in samples)
            present = {self.evidence[i]["side"] for i in ids}
            label = ("变更命中 " + str(count) + " 处" if count else "仅文件线索") if ids else "缺少对应材料"
            if group == "ui" and not ids:
                label = "缺少前端证据"
            if scene != "全新安装" and "release" not in present:
                label += "，缺少相应发布版证据"
            if "target" not in present:
                label += "，需补目标材料"
            rows.append(dict(scenario=scene, observed_control=label, status=UNKNOWN,
                             next_check=check, evidence_ids=list(dict.fromkeys(ids))))
        self.extra["upgrade_matrix"] = rows
        self.extra["release"] = self.ctx.get("release")
        self.extra["development_base"] = self.ctx.get("base")

    def result(self):
        if self.dims:
            for c in self.focus:
                for side, path, n, line in self.changed(c):
                    self.site(c, side, path, n, line)
                if "upgrade" in self.dims:
                    self.config(c)
            if "globalization" in self.dims:
                self.global_resources()
                if self.focus:
                    _check_schedule(self)
            if "upgrade" in self.dims and self.focus:
                self.matrix()
        self.extra.update(evidence=list(self.evidence.values()), findings=self.rows)
        return self.extra


def analyze(ctx, dimensions=None):
    return _Scan(ctx, dimensions).result()


def markdown(extra):
    lines = []
    if extra.get("upgrade_matrix"):
        lines += ["", "## 升级继承与回退", "",
                  "开发基线 " + _esc(extra.get("development_base") or "未知") +
                  "，发布版 " + _esc(extra.get("release") or "未提供，不使用开发基线替代发布材料") + "。",
                  "", "文件线索仅表示材料可见。业务兼容性、运行时生效顺序与回退能力均待核实。", "",
                  "| 场景 | 现状 | 证据节选 | 判定 | 验证要点 |", "|---|---|---|---|---|"]
        for r in extra["upgrade_matrix"]:
            lines.append("| " + " | ".join(_esc(v) for v in (
                r["scenario"], r["observed_control"], " ".join(r["evidence_ids"][:3]) or "待补",
                r["status"], r["next_check"])) + " |")
    if extra.get("findings"):
        lines += ["", "## 专项静态补证", "", "以下按命中点列出，旧版材料只供对照。状态仅针对可见片段，未作为新问题重复计数。",
                  "", "| 规则 | 位置 | 局部观察 | 判定 | 证据节选 |", "|---|---|---|---|---|"]
        for r in extra["findings"][:60]:
            lines.append("| " + " | ".join(_esc(v) for v in (r["rule_id"], f"{r['path']}:{r['line']}",
                         r["observed_control"], r["status"], " ".join(r["evidence_ids"][:3]))) + " |")
        if len(extra["findings"]) > 60:
            lines += ["", "此处仅列 60 行，完整补证见 JSON。"]
    return "\n".join(lines) + ("\n" if lines else "")


def transition_sample(hour, minute, zone, year=2025):
    """A reproducible calendar probe, no scheduler logic or actual scheduling."""
    start = datetime(year, 1, 1, hour, minute)
    try:
        ZoneInfo(zone)
    except (ValueError, ZoneInfoNotFoundError):
        return {"state": "unknown", "year": year, "reason": "离线时区材料不足"}
    counts = defaultdict(int)
    for offset in range((datetime(year+1, 1, 1)-datetime(year, 1, 1)).days):
        item = civil_time(start+timedelta(days=offset), zone)
        counts[item["state"]] += 1
        if item["day_hours"] != 24:
            counts["short" if item["day_hours"] < 24 else "long"] += 1
    return {"state": "calendar", "year": year, "days": dict(counts)}


def _check_schedule(scan):
    """Only resolve exact config key references. Do not publish times, values or input strings."""
    configs = defaultdict(list)
    changed = {c["path"]: c for c in scan.focus}
    for p, text in scan.files.items():
        if p.lower().endswith(CONFIG) and not SKIP.search(p) and not _locale(p):
            for key, (n, value) in _keys(text, p).items():
                if re.fullmatch(r"['\x22]?(?:[A-Za-z_+-]+/){1,2}[A-Za-z0-9_+-]+['\x22]?|UTC", value):
                    configs[key].append((p, n, value.strip("'\"")))
    cache = {}
    samples = []
    for p, text in scan.files.items():
        if SKIP.search(p) or not p.endswith((".java", ".py", ".kt")) or "cron" not in text.lower():
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if line.lstrip().startswith(("//", "#", "*")):
                continue
            cron = re.search(r"""\bcron\s*=\s*['"](?:\d{1,2}\s+)?(\d{1,2})\s+(\d{1,2})\s+\*\s+\*\s+[*?]['"]""", line, re.I)
            tz = re.search(r"""\b(?:time_?zone|zone|tz)\s*=\s*['"]([^'"]+)['"]""", line, re.I)
            if not (cron and tz):
                continue
            key = re.fullmatch(r"\$\{([\w.-]+)\}", tz[1])
            refs = configs[key[1]] if key else []
            c = changed.get(p)
            if c and (c.get("added") or c.get("kind") not in ("add", "snapshot")) and n not in c.get("added", ()):
                c = None
            if not c:
                c = next((changed[path] for path, i, _ in refs if path in changed and
                          (changed[path]["kind"] in ("add", "snapshot") or i in changed[path].get("added", ()))), None)
            if not c:
                continue
            ids = [scan.ev(p, n)]
            if key:
                ids += [scan.ev(path, i, "target", key[1]) for path, i, _ in refs]
            if key and len(refs) != 1:
                scan.add(c, "TIME-003", "站点时区配置缺失或存在多个来源，不能推定运行时实际生效值", ids)
                continue
            zone = refs[0][2] if key else tz[1]
            if not re.fullmatch(r"(?:[A-Za-z_+-]+/){1,2}[A-Za-z0-9_+-]+|UTC", zone):
                continue
            h, m = int(cron[2]), int(cron[1])
            if h > 23 or m > 59:
                continue
            group = h, m, zone
            if group not in cache:
                if len(cache) >= 32:
                    scan.add(c, "TIME-003", "本地日历组合超过 32 个，待按站点分批核实", ids)
                    continue
                cache[group] = transition_sample(h, m, zone)
            sample = cache[group]
            samples.append(dict(evidence_ids=ids, **sample))
            if sample["state"] == "calendar":
                days = sample["days"]
                scan.add(c, "TIME-003", "按可见配置离线推演 2025 年日历，短日 %s 天、长日 %s 天，"
                         "指定时刻缺失 %s 天、重复 %s 天。调度器的处理策略及站点覆盖待核"
                         % tuple(days.get(k, 0) for k in ("short", "long", "gap", "fold")), ids)
            else:
                scan.add(c, "TIME-003", "缺少离线时区数据库或无法解析指定时区，待补调度材料", ids)
    if samples:
        scan.extra["calendar_samples"] = samples
