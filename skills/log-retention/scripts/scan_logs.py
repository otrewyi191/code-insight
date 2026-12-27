#!/usr/bin/env python3
"""Offline, read-only evidence inventory for log rotation and retention (Python 3.9+)."""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import xml.etree.ElementTree as ET

MAX_BYTES = 2 * 1024 * 1024
EXCLUDE = set(""".git .svn .hg .gradle .mypy_cache .tox .pytest_cache __pycache__ .venv venv
env build target dist site-packages vendor node_modules .idea .vscode .agents .claude
.cline .codex .opencode .cursor .cache .next .ruff_cache""".split())
SOURCE = {".py", ".java", ".kt", ".sql", ".sh", ".bash", ".ps1"}
CONFIG = {".xml", ".yaml", ".yml", ".properties", ".ini", ".cfg", ".json", ".conf", ".service", ".tf", ".tfvars"}
HANDLERS = {
    "RotatingFileHandler": [("maxBytes", 2, 0), ("backupCount", 3, 0)],
    "TimedRotatingFileHandler": [("when", 1, "h"), ("interval", 2, 1),
                                 ("backupCount", 3, 0), ("utc", 6, False)]
}
UNKNOWN = "动态值或不支持"
SAFE = re.compile(r"(?:-?\d{1,16}(?:\.\d+)?\s*(?:[kmgt]i?b?|[smhdw]|days?|hours?|minutes?|months?|weeks?|years?)?"
                  r"|true|false|midnight|w[0-6]|[smhd]|daily|weekly|monthly|yearly|hourly|size-and-time|size|time"
                  r"|P(?=\d|T)[0-9YMWDTHS.]{1,24})", re.I)


def safe(value):
    """Do not copy arbitrary expressions, strings, XML or dict values to reports."""
    if isinstance(value, (str, float, int, bool)):
        value = str(value).strip()
        if len(value) <= 40 and SAFE.fullmatch(value):
            return value
    return UNKNOWN


def constant(node, depth=0):
    if depth > 8:
        return None
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Mult, ast.Add)):
        a, b = constant(node.left, depth+1), constant(node.right, depth+1)
        if all(type(v) is int and 0 <= v < 10**16 for v in (a, b)):
            return a * b if isinstance(node.op, ast.Mult) else a + b
    return None


def python_handlers(text, add):
    tree = ast.parse(text)
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "logging.handlers":
            for imp in node.names:
                aliases[imp.asname or imp.name] = imp.name
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        attr = getattr(node.func, "attr", "")
        name = getattr(node.func, "id", "")
        name = attr or aliases.get(name, name)
        if name not in HANDLERS:
            continue
        kws = {item.arg: item.value for item in node.keywords}
        args = node.args
        star = any(isinstance(v, ast.Starred) for v in args)
        settings = {}
        for key, pos, default in HANDLERS[name]:
            if key in kws:
                val = safe(constant(kws[key]))
            elif star or None in kws:
                val = UNKNOWN
            elif pos < len(args):
                val = safe(constant(args[pos]))
            else:
                val = safe(default) + "（默认）"
            settings[key] = val
        if name == "RotatingFileHandler":
            note = "备份按份数计，maxBytes 按字节计。核对 handler 是否实际挂载。"
            if any(v.split("（")[0] == "0" for v in settings.values()):
                note = "maxBytes 或 backupCount 为零，内置大小轮转不会产生正常备份。检查外部清理。"
        else:
            note = "按时间轮转由写入触发，backupCount 为归档份数，不能直接换算成保证留存天数。"
            if settings["backupCount"].split("（")[0] == "0":
                note += "此处理器未按份数删除旧归档。"
        add(node.lineno, "Python " + name, settings, note)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        pairs = {constant(k): constant(v) for k, v in zip(node.keys, node.values)
                 if isinstance(k, ast.Constant) and isinstance(k.value, str)}
        cls = pairs.get("class")
        if isinstance(cls, str) and cls.startswith("logging.handlers."):
            name = cls.rsplit(".", 1)[-1]
            if name in HANDLERS:
                settings = {k: safe(pairs[k]) if k in pairs else UNKNOWN for k, _, _ in HANDLERS[name]}
                add(node.lineno, "Python dictConfig " + name, settings,
                    "字典声明。继续核查 dictConfig 引用、实际绑定和动态覆盖。")



def tag(el):
    return el.tag.split("}")[-1].lower()


def pattern_info(pattern, settings):
    m = re.search(r"%d\{([^{}]+)\}", pattern, re.I)
    if m:
        fmt = m.group(1).split(",")[0]
        settings["日期模式"] = fmt if re.fullmatch(r"[yMdHmsSwW_.: /-]{1,40}", fmt) else UNKNOWN
    ext = re.search(r"\.(gz|zip|xz|bz2|zst|lz4)$", pattern, re.I)
    if ext:
        settings["压缩后缀"] = ext.group(1).lower()


def xml_handlers(text, add):
    if re.search(r"<!\s*(?:ENTITY|DOCTYPE)\b", text, re.I):
        raise ValueError("DTD")
    root = ET.fromstring(text)
    # File-level evidence for XML. Reference matching does not prove profile activation.
    refs = {el.get("ref") for el in root.iter() if tag(el) in ("appender-ref", "appenderref") and el.get("ref")}
    for el in root.iter():
        if tag(el) == "console" or "consoleappender" in el.get("class", "").lower():
            add(None, "控制台输出", {"同一文件内引用": "有" if el.get("name") in refs else "待核"},
                "控制台输出需核对进程、容器或主机接管和转发，不证明有任何远端留存。")
    for index, el in enumerate((x for x in root.iter() if tag(x) in
                               {"appender", "rollingfile", "rollingrandomaccessfile"}), 1):
        settings = {"追加器序号": str(index), "同一文件内引用": "有" if el.get("name") in refs else "待核"}
        if tag(el) == "appender":
            cls = el.get("class", "")
            if "rollingfile" not in cls.lower() and not any(tag(x) == "rollingpolicy" for x in el.iter()):
                continue
            keys = ("maxHistory", "totalSizeCap", "maxFileSize", "cleanHistoryOnStart",
                    "minIndex", "maxIndex")
            for child in el.iter():
                for key in keys:
                    if tag(child) == key.lower():
                        settings[key] = safe(child.text)
                if tag(child) == "filenamepattern":
                    pattern_info(child.text or "", settings)
            note = "核对 Appender 引用及 profile。maxHistory 取决于滚动周期，容量约束可能提前清理。"
            fmt = settings.get("日期模式", "")
            periods = {"yyyy-MM-dd": "日", "yyyyMMdd": "日", "yyyy-MM": "月", "yyyyMM": "月",
                       "yyyy-MM-dd-HH": "小时", "yyyy-MM-dd_HH": "小时"}
            if fmt in periods and "maxHistory" in settings:
                settings["主日期模式所示周期"] = periods[fmt]
            if settings.get("maxHistory") == "0":
                note = "历史清理已配置为 0，核对外部策略。"
            if "totalSizeCap" in settings and settings.get("maxHistory", "0") in ("0", UNKNOWN):
                note += "需确认 maxHistory 正值，单独设置 totalSizeCap 不能确认启用容量清理。"
            add(None, "Logback", settings, note)
        else:
            pattern_info(el.get("filePattern", ""), settings)
            mapping = {"sizebasedtriggeringpolicy": ("size",),
                       "timebasedtriggeringpolicy": ("interval", "modulate"),
                       "defaultrolloverstrategy": ("max", "min"),
                       "directwriterolloverstrategy": ("maxFiles",),
                       "iflastmodified": ("age",), "ifaccumulatedfilesize": ("exceeds",),
                       "ifaccumulatedfilecount": ("exceeds",)}
            for child in el.iter():
                name = tag(child)
                if name in {"delete", "crontriggeringpolicy", "timebasedtriggeringpolicy"}:
                    settings[name] = "存在"
                for key in mapping.get(name, ()):
                    if key in child.attrib:
                        settings[name + "." + key] = safe(child.get(key))
            add(None, "Log4j2", settings, "索引上限与保留天数分开。检查 Delete 执行时机、路径、条件组合及文件匹配范围。")


PROPERTIES = {
    "maxhistory": "max-history", "totalsizecap": "total-size-cap", "maxfilesize": "max-file-size",
    "cleanhistoryonstart": "clean-history-on-start", "filenamepattern": "file-name-pattern",
    "timeinterval": "time-interval", "strategy": "strategy", "filepattern": "file-pattern",
    "maxsize": "max-size", "maxfile": "max-file", "containerlogmaxsize": "containerLogMaxSize",
    "containerlogmaxfiles": "containerLogMaxFiles", "retentionindays": "retention_in_days",
    "retentionperiod": "retention_period", "maxbytes": "maxBytes", "backupcount": "backupCount",
}


def key_value(path, lineno, raw, add):
    stem, _, leaf = path.lower().rpartition(".")
    service = re.match(r"^services\.([^.]+)\.logging(?:\.|$)", path, re.I)
    if service:
        # Avoid copying arbitrary compose field names or interpolation values.
        group = "Compose-" + hashlib.sha256(service[1].encode("utf8", "replace")).hexdigest()[:8]
        handler = add
        def add(line, kind, settings, note):
            handler(line, kind, settings, note, group=group)
    token = leaf.replace("-", "").replace("_", "")
    key = PROPERTIES.get(token)
    if token == "compress" and "log" in stem:
        add(lineno, "容器日志配置", {"compress": safe(raw)}, "核对日志驱动及其压缩选项是否启用。")
        return
    if (token == "driver" and "log" in stem) or token == "logdriver":
        known = {"local", "json-file", "journald", "syslog", "fluentd", "awslogs", "gelf", "none", "splunk"}
        add(lineno, "容器驱动", {"driver": raw if isinstance(raw, str) and raw in known else UNKNOWN},
            "核实容器标准输出及错误流实际交由哪一层接管，检查驱动默认值和实例覆盖。")
        return
    if token in {"retentionenabled", "retentiondeletedelay", "retentiondays", "retentionperiodinms"}:
        add(lineno, "平台留存线索", {token: safe(raw)}, "复核实际租户、采集路径、压缩器及删除开关。")
        return
    if leaf == "min_age" and "phases.delete" in stem:
        add(lineno, "索引生命周期", {"delete.min_age": safe(raw)}, "核对索引绑定、阶段切换起点和删除动作。")
        return
    if token in {"maxretentionsec", "systemmaxuse", "runtimemaxuse", "systemmaxfilesize", "runtimemaxfilesize"}:
        add(lineno, "主机日志服务", {token: safe(raw)}, "核对主机服务、持久化目录、空间竞争及配置片段优先级。")
        return
    if stem.startswith("appender.") and leaf in {
        "max", "min", "maxfiles", "age", "size", "interval", "modulate", "exceeds", "filepattern"
    }:
        values = {}
        if leaf == "filepattern":
            pattern_info(raw if isinstance(raw, str) else "", values)
        if not values:
            values[leaf] = safe(raw)
        add(lineno, "Log4j2 属性候选", values, "按 Appender、触发器和删除策略分组，核对实际实现。")
        return
    if not key:
        return
    if stem == "logging.file" and key in {"max-size", "max-history"}:
        kind, note = "Spring 兼容属性候选", "按项目版本检查属性是否仍有效。"
    elif "rollingpolicy" in re.sub(r"[-_]", "", stem) and "log" in stem:
        kind, note = "Spring 日志属性", "核对实际日志实现、配置文件激活顺序及外部覆盖。"
    elif key in {"max-size", "max-file", "containerLogMaxSize", "containerLogMaxFiles"}:
        if "log" not in stem and not key.startswith("container"):
            return
        kind, note = "容器日志配置", "检查实际驱动及节点策略，独立于应用内归档。"
    elif key in {"maxBytes", "backupCount"} and ("handler" in stem or "log" in stem):
        kind, note = "Python 配置候选", "核对 handler 类型、挂载及加载路径。"
    elif key in {"retention_in_days", "retention_period"}:
        kind, note = "平台留存线索", "需核对是否属于目标日志、租户和存储层。"
    else:
        return
    values = {}
    if key in {"file-name-pattern", "file-pattern"}:
        pattern_info(raw if isinstance(raw, str) else "", values)
        if not values:
            values[key] = UNKNOWN
    else:
        values[key] = safe(raw)
    add(lineno, kind, values, note)


def config(text, ext, add):
    if ext == ".json":
        stack = [("", json.loads(text))]
        while stack:
            parent, obj = stack.pop()
            if isinstance(obj, dict):
                for k, v in obj.items():
                    name = (parent + "." + k).strip(".")
                    if isinstance(v, (dict, list)):
                        stack.append((name, v))
                    else:
                        key_value(name, None, v, add)
            elif isinstance(obj, list):
                stack.extend((parent, v) for v in obj)
        return
    levels = []
    for i, line in enumerate(text.splitlines(), 1):
        if line.strip() == "---":
            levels = []
        m = re.match(r"""^(\s*)["']?([A-Za-z0-9_.-]+)["']?\s*[:=]\s*(.*)$""", line)
        if not m:
            continue
        indent, key, value = m.groups()
        while levels and levels[-1][0] >= len(indent):
            levels.pop()
        value = value.split("#", 1)[0].strip().strip("'\"")
        name = ".".join([part for _, part in levels] + [key])
        if not value and ext in {".yml", ".yaml"}:
            levels.append((len(indent), key))
        else:
            key_value(name, i, value, add)


def logrotate(text, add):
    for i, line in enumerate(text.splitlines(), 1):
        m = re.fullmatch(r"\s*(rotate|maxage|minsize|maxsize|size|daily|hourly|weekly|monthly|yearly|"
                         r"compress|delaycompress|copytruncate|nocopytruncate|nocompress)"
                         r"(?:\s+([^\s#]+))?\s*(?:#.*)?", line, re.I)
        if m:
            add(i, "logrotate", {m[1].lower(): safe(m[2]) if m[2] else "存在"},
                "核对全局继承、实际文件匹配、触发频率、服务重新打开文件的行为。")


def custom(text, add):
    for i, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith(("#", "//", "*", "--")):
            continue
        setters = re.finditer(r"\bset(MaxHistory|TotalSizeCap|MaxFileSize|CleanHistoryOnStart)\s*\(([^)]{0,80})\)", line)
        matches = list(setters)
        if matches:
            for match in matches:
                add(i, "Java 编程式配置候选", {match[1]: safe(match[2].strip('"'))},
                    "按对象类型确认日志策略与生效路径，排除同名方法。")
            continue
        if re.search(r"log|audit|日志|审计", line, re.I) and re.search(
            r"(?:purge|expire|clean|delete|retention|remove|unlink|\bTTL\b|\bmtime\b|老化|清理|过期)", line, re.I):
            if re.search(r"audit|审计", line, re.I):
                interval = re.search(r"""interval\s+['"]?(\d{1,6})\s+([a-z]+)""", line, re.I)
                values = {"interval": safe(interval[1] + " " + interval[2])} if interval else {}
                add(i, "审计清理线索", values, "核对表与分区、时间字段和时区、任务调度、删除批次、失败恢复及审计留存要求。")
            else:
                add(i, "自定义老化线索", {}, "关键词匹配，需核对是否操作日志以及实际触发、条件、范围与异常分支。")


def _walk(root, out, skipped):
    own = Path(__file__).resolve().parent.parent

    def walk_error(err):
        skipped.append({"path": "子目录", "reason": "遍历失败"})

    for directory, dirs, files in os.walk(root, onerror=walk_error, followlinks=False):
        parent = Path(directory)
        dirs[:] = sorted(n for n in dirs if n.lower() not in EXCLUDE and
                         not (parent/n).is_symlink() and parent/n not in
                         (own, own.parent/"code-to-design", own.parent/"code-insight", own.parent/"code-health",
                          own.parent/"dfx-review", own.parent/"hotspot-analysis", own.parent/"refactor-advisor", out, root/"docs"/"reverse-design") and
                         (parent/n).resolve() == parent/n and not (parent/n/".code-to-design-output").is_file())
        for file in sorted(files):
            path = parent / file
            ext = path.suffix.lower()
            rotate = any("logrotate" in s.lower() for s in path.relative_to(root).parts)
            if ext not in SOURCE | CONFIG and not (rotate and ext in {"", ".logrotate"}):
                continue
            if file in {"log-retention.json", "package-lock.json", "composer.lock"}:
                continue
            if path.is_symlink() or not path.is_file() or path.resolve().parent != parent:
                continue
            rel = path.relative_to(root).as_posix()
            if re.search(r"(?:^|[./_-])(?:secrets?|credentials?|private[-_]?key|passwords?)(?:[./_-]|$)", rel, re.I):
                continue

            try:
                with path.open("rb") as f:
                    content = f.read(MAX_BYTES+1)
                if len(content) > MAX_BYTES:
                    skipped.append({"path": rel, "reason": "超过 2 MiB"})
                    continue
                yield rel, content.decode("utf-8-sig")
            except (OSError, UnicodeError) as e:
                skipped.append({"path": rel, "reason": type(e).__name__})


PENDING = {
    "应用": "核对当前服务、环境和 Logger 到输出端的绑定、动态配置及清理时机",
    "主机": "补主机轮转和日志服务配置、执行计划、目录及重新打开文件行为",
    "容器": "补标准输出接管链、驱动、节点策略、重启与实例数量",
    "集中平台": "补租户、日志组或索引映射、保留策略、删除开关及生效记录",
    "审计数据": "如存在独立审计表或审计文件，补保留要求、生命周期与执行计划",
}


def _policy(f):
    k = f["kind"]
    settings = f["settings"]
    layer, dest, actor = "应用", "日志文件", k
    if k in ("主机日志服务", "logrotate"):
        layer, dest, actor = "主机", "系统或应用文件", "journald" if "主机" in k else "logrotate"
    elif "容器" in k:
        layer, dest, actor = "容器", "标准输出与错误流", "日志驱动或节点"
    elif k == "控制台输出":
        layer, dest, actor = "应用", "标准输出或错误流", "接管者待确认"
    elif "平台" in k or "索引" in k:
        layer, dest, actor = "集中平台", "采集或存储层", "平台策略待核实"
    elif "审计" in k:
        layer, dest, actor = "审计数据", "文件或表待核实", "应用或数据库"
    elif k == "自定义老化线索":
        dest, actor = "待核实", "任务或脚本待核实"
    unknown = "待核"

    def labels(*keys):
        return "，".join(key + "=" + str(settings[key]) for key in keys if key in settings) or unknown

    window = labels("age", "maxage", "max-history", "maxHistory", "MaxHistory", "主日期模式所示周期",
                    "iflastmodified.age", "retention_in_days", "retention_period", "retentiondays",
                    "retentionperiodinms", "delete.min_age", "maxretentionsec")
    if k == "审计清理线索":
        window = labels("interval")
    unit = labels("maxBytes", "max-file-size", "maxFileSize", "MaxFileSize", "max-size", "maxsize",
                  "containerLogMaxSize", "sizebasedtriggeringpolicy.size", "systemmaxfilesize", "runtimemaxfilesize")
    copies = labels("max-file", "containerLogMaxFiles", "backupCount", "rotate", "minIndex", "maxIndex",
                    "defaultrolloverstrategy.min", "defaultrolloverstrategy.max", "directwriterolloverstrategy.maxFiles",
                    "ifaccumulatedfilecount.exceeds", "max", "min", "maxfiles")
    cap = labels("totalSizeCap", "total-size-cap", "TotalSizeCap", "ifaccumulatedfilesize.exceeds", "systemmaxuse",
                 "runtimemaxuse")
    rotation = labels("日期模式", "interval", "size", "minsize", "daily", "weekly", "hourly", "monthly", "yearly",
                      "timebasedtriggeringpolicy.interval", "crontriggeringpolicy", "when", "time-interval", "strategy")
    if k == "审计清理线索":
        rotation = "核对删除触发条件"
    elif k.endswith("TimedRotatingFileHandler"):
        rotation, window = labels("when", "interval", "utc"), unknown
    elif rotation == unknown and unit != unknown:
        rotation = "大小阈值线索"
    estimate = None
    if k == "Python RotatingFileHandler":
        raw = [settings[t].split("（", 1)[0] for t in ("maxBytes", "backupCount")]
        if all(re.fullmatch(r"[1-9][0-9]{0,15}", n) for n in raw):
            size, backups = map(int, raw)
            estimate = (f"单实例、单处理器，活动文件及 {backups} 份未压缩备份均接近轮转阈值时，"
                        f"名义占用 {size} × ({backups} + 1) = {size*(backups+1)} 字节。"
                        "未计超大单条记录、其他实例和额外副本，不是硬上限。")
    return dict(id=f["id"], service=f["service"], environment=f["environment"], layer=layer, destination=dest,
                actor=actor, rotation=rotation, max_file=unit, copies=copies, retention=window, total_cap=cap,
                compression=labels("压缩后缀", "compress", "delaycompress", "nocompress"),
                condition=f["note"], estimate=estimate, status="证据不足，待确认")


def _detect_targets(text, ext, add):
    if ext in (".java", ".py", ".kt", ".cfg", ".ini", ".conf", ".yml", ".yaml", ".json", ".properties"):
        seen = set()
        for lineno, raw in enumerate(text.splitlines(), 1):
            if raw.lstrip().startswith(("#", "//", "*", "--")):
                continue
            if "console" not in seen and re.search(
                    r"StreamHandler\b|sys\.std(?:out|err)\b|System\.(?:out|err)\.print|ConsoleAppender|"
                    r"\bappender\.\w+\.type\s*=\s*Console\b", raw):
                seen.add("console")
                add(lineno, "控制台输出", {}, "存在控制台或流处理线索，确认实际目标以及进程、主机、容器接管关系。")
            if "forward" not in seen and re.search(r"fluentd|fluent-bit|filebeat|logstash|awslogs|cloudwatch|promtail|loki", raw, re.I):
                seen.add("forward")
                add(lineno, "平台采集线索", {}, "确认目标租户和日志组映射。仅有转发或接入线索无法推定远端保留。")


def _policies(files, skipped, ctx=None):
    found = []
    ctx = ctx or {}
    scanned = 0
    repo = ctx.get("repo", "")
    prefix = str(repo) + "-" if repo else ""
    for rel, text in files:
        path = Path(rel)
        ext = path.suffix.lower()
        rotate = any("logrotate" in s.lower() for s in path.parts)
        if ext not in SOURCE | CONFIG and not (rotate and ext in {"", ".logrotate"}):
            continue
        if path.name in {"log-retention.json", "package-lock.json", "composer.lock"}:
            continue
        if re.search(r"(?:^|[./_-])(?:secrets?|credentials?|private[-_]?key|passwords?)(?:[./_-]|$)", rel, re.I):
            continue
        if len(text.encode("utf-8", "replace")) > MAX_BYTES:
            skipped.append({"path": rel, "reason": "超过 2 MiB"})
            continue
        env = re.search(r"(?:^|[./_-])(prod(?:uction)?|dev|staging|test|qa|uat|local)(?:[./_-]|$)", rel, re.I)
        parent = path.parts[0] if len(path.parts) > 1 else ""
        service = parent if parent and parent not in ("src", "logs", "etc", "conf", "resources", "deploy") else "待核"
        profile = env[1].lower() if env else "待核"

        def add(line, kind, settings, note, *, group=None):
            found.append(dict(id=prefix+"LOG-%03d" % (len(found)+1), path=rel, line=(line or 1) if ctx else line, kind=kind,
                              locator="line" if line else "file",
                              service=group or service, environment=profile, settings=settings, note=note,
                              version=ctx.get("target"), status="静态候选"))

        try:
            scanned += 1
            if rotate:
                logrotate(text, add)
            if ext == ".xml" and re.search("rollingfile|rollingpolicy|rollingrandomaccessfile|console", text, re.I):
                xml_handlers(text, add)
            if ext in CONFIG - {".xml"}:
                config(text, ext, add)
            if ext == ".py" and "RotatingFileHandler" in text:
                python_handlers(text, add)
            if ext in SOURCE:
                custom(text, add)
            _detect_targets(text, ext, add)
        except (OSError, UnicodeError, SyntaxError, ValueError, RecursionError, ET.ParseError, OverflowError) as e:
            skipped.append({"path": rel, "reason": type(e).__name__})
    policies = [_policy(f) for f in found]
    layers = {p["layer"] for p in policies}
    deletion = any(f["kind"] in ("平台留存线索", "索引生命周期") for f in found)
    pending = [layer + ("（有候选）" if layer in layers else "（未检出）") + " · " + note
               for layer, note in PENDING.items()]
    return dict(version=2, run_id=ctx.get("run_id"), repo=repo, base=ctx.get("base"), target=ctx.get("target"),
                summary=dict(scanned_files=scanned, findings=len(found), skipped_files=len(skipped),
                             effective="未核实", remote_retention="策略线索待核" if deletion else "证据不足，待确认"),
                findings=found, policies=policies, pending=pending, skipped=skipped)


def scan(root, out):
    skipped = []
    return _policies(_walk(root, out, skipped), skipped)


def _write(data, out):
    out.mkdir(parents=True, exist_ok=True)
    for name, content in (("log-retention.md", markdown(data)),
                          ("log-retention.json", json.dumps(data, ensure_ascii=False, indent=2)+"\n")):
        with (out / name).open("x", encoding="utf-8") as f:
            f.write(content)


def review(ctx, out):
    """Read the selected immutable target snapshot exactly once."""
    out = Path(out)
    if any(p.is_symlink() for p in (out, *out.parents)) or any(
            (out / name).exists() or (out / name).is_symlink() for name in ("log-retention.md", "log-retention.json")):
        raise FileExistsError("输出路径受保护，请使用新目录")
    data = _policies(((p, ctx["after"][p]) for p in sorted(ctx["after"])), [], ctx)
    _write(data, out)
    return data



def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace(
        "|", "&#124;").replace("\n", " ").replace("\r", " ").replace("`", "&#96;").replace("[", "&#91;")


def markdown(data):
    stats = data["summary"]
    lines = ["# 日志老化专项分析", "",
             f"读取 {stats['scanned_files']} 个文件，找到 {stats['findings']} 条静态候选，"
             f"{stats['skipped_files']} 个文件或目录需补查。运行时是否生效、清理是否成功均未核实。",
             "", "扫描范围限定为可见的 UTF-8 代码与配置。排除常见依赖、缓存、敏感文件名、符号链接及超过 2 MiB 的文件。",
             "", "## 服务与去向", "",
                    "服务及环境由路径或配置层级推测，未证实激活。每行对应可独立定位的配置或线索，跨行不自动拼接。",
                    "份数不折算成天数，滚动不等同于删除，转发不等同于远端保留。", ""]
    if data.get("policies"):
        lines += ["| 证据 | 服务候选 / 环境 | 层与去向 | 滚动 | 单文件 | 份数或索引 | 保留时间或周期 | 总量 | 压缩 | 可能的执行者 |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
        for p in data["policies"]:
            lines.append("| " + " | ".join(map(esc, [p["id"], p["service"] + " / " + p["environment"],
                          p["layer"] + " · " + p["destination"], p["rotation"], p["max_file"], p["copies"],
                          p["retention"], p["total_cap"], p["compression"], p["actor"]])) + " |")
        estimates = [p["id"]+" · "+p["estimate"] for p in data["policies"] if p.get("estimate")]
        if estimates:
            lines += ["", "### 容量测算", ""] + ["- "+esc(t) for t in estimates]
    lines += ["", "## 各层待核实材料", ""] + ["- "+esc(t) for t in data.get("pending", [])]
    lines += ["", "## 静态证据", ""]
    if data["findings"]:
        lines += ["| 编号 | 来源 | 组件或线索 | 配置摘要 | 核实重点 |", "|---|---|---|---|---|"]
        for f in data["findings"]:
            where = f["path"] + (":" + str(f["line"]) if f["line"] else "")
            settings = "，".join(f"{k}={v}" for k, v in f["settings"].items()) or "待核对"
            lines.append("| " + " | ".join(map(esc, [f["id"], where, f["kind"], settings, f["note"]])) + " |")
    else:
        lines.append("当前范围未检出可识别的老化配置。需补查运行参数、框架默认行为、主机、容器与集中平台。")
    lines += ["", "## 生效条件与验证", "",
              "- 从日志写入位置追踪实际目标和配置加载顺序。区分环境、服务、实例和文件，避免混合不同策略。",
              "- 分开核实应用归档、主机轮转、容器标准输出、集中平台与审计表的删除规则。",
              "- 如需实测，在独立测试目录验证跨周期写入、容量耗尽、重启及清理失败后的日志与告警。"]
    if data["skipped"]:
        lines += ["", "## 跳过的材料", ""]
        lines.extend("- " + esc(s["path"]) + " · " + s["reason"] for s in data["skipped"])
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    root, out = args.root.resolve(), args.out.resolve()
    if not root.is_dir() or out == root or out in root.parents or (out.exists() and not out.is_dir()):
        parser.error("请指定有效的工程目录和独立的输出子目录或外部目录。")
    targets = [out/"log-retention.md", out/"log-retention.json"]
    if any(p.is_symlink() for p in (args.out, *args.out.parents)) or any(p.exists() or p.is_symlink() for p in targets):
        parser.error("输出路径是符号链接或已有同名报告，请使用新目录。")
    data = scan(root, out)
    _write(data, out)
    print(json.dumps(data["summary"], ensure_ascii=True))


if __name__ == "__main__":
    main()
