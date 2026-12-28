"""Only static text and ASTs. No source values are included in records."""
import hashlib
import io
import re
import tokenize
from collections import Counter, defaultdict
from pathlib import PurePosixPath

from spans import _java, _python

# A fact is a reason to ask a question. No pattern here decides compliance.
SIGNS = {
 "api": ("接口契约", r"@(?:\w+\.)*(?:GetMapping|PostMapping|PutMapping|PatchMapping|DeleteMapping|RequestMapping|RequestBody|Path|GET|POST|PUT|DELETE|route|api_view|FeignClient|RestController|GrpcService)\b|\b(?:rpc|add_api_route|add_url_rule|urlpatterns|APIRouter)\b"),
 "query": ("查询", r"\bselect\s+[\w.*(]|\.(?:query\w*|findBy\w*|findAll|getBy\w*|filter|fetchall)\s*\("),
 "batch": ("批量处理", r"\b(?:\w*batch\w*|bulk\w*|saveAll|executemany|addAll)\b"),
 "third": ("第三方或他人信息获取", r"third[_ -]?party|other[_ -]?user|external[_ -]?(?:user|info|data)|(?:fetch|get)(?:User|Profile|Partner|Remote)|(?:sftp|ftp|partner|remote)\w*\s*\.\s*(?:get|fetch|read|download|pull)|第三方|他人信息"),
 "schema": ("表、字段或索引变更", r"\b(?:create|alter|drop|rename|truncate)\s+(?:unique\s+)?(?:table|index|column|type|view|constraint|sequence)|\b(?:add|drop|alter|rename)\s+column|primary\s+key|not\s+null|unique\s*\(|\b(?:create_table|alter_column|add_column|drop_column|AddField|CreateModel)\b|<(?:addColumn|createTable|dropColumn|createIndex)"),
 "external": ("外部连接或调用", r"(?:sftp|paramiko|ftpclient|feignclient|resttemplate|webclient|httpclient|httpx|urlopen|okhttp|jsch|grpc|rpcclient|sshclient|socket|dubbo|requests\.(?:get|post|request|put))\w*|(?:ssh|scp|ftp)\s+|(?:https?|ssh|sftp|ftp)://|\.connect\s*\("),
 "address": ("地址与端口", r"\b(?:ip|ipv[46]|inet\w*|[a-z_]*(?:host|hostname|ipaddress|address|url|endpoint|listen|cidr)|port|domain|bind|dns|proxy)\b|\b(?:[a-f\d]{1,4}:){2,}|::[a-f\d]|(?:\d+\.){3}\d+"),
 "schedule": ("周期调度", r"@(?:Scheduled|periodic_task|scheduler\.\w+|repeat_every)|\b(?:cron|crontab|fixedDelay|fixedRate|add_job|scheduleAtFixedRate|CronJob|quartz|beat_schedule)\b"),
 "async": ("异步任务", r"@(?:Async|shared_task|task|celery\.task|app\.task)\b|async\s+def|CompletableFuture|\.submit\s*\(|\.delay\(|\b(?:create_task|run_async|send_task|apply_async)\s*\("),
 "message": ("消息消费或发布", r"@(?:KafkaListener|RabbitListener|JmsListener|EventListener|StreamListener|SqsListener)|\b(?:KafkaConsumer|KafkaProducer|KafkaTemplate|RabbitTemplate|JmsTemplate)\b|\b(?:basic_consume|basic_publish|subscribe|publishEvent|convertAndSend)\s*\(|\b(?:producer\.send|consumer\.poll)\s*\("),
 "file": ("文件传输或落地", r"(?:download|upload|unzip|extractall|copyfile|read_csv|to_csv|tempfile|multipartfile|zipfile|tmpdir|importFile|exportFile|exportData|\bFiles\.|(?:sftp|ftp)\.(?:get|put)|open\s*\()"),
 "write": ("数据写入或状态转换", r"\b(?:insert\s+into|update\s+[\w.]+\s+set|delete\s+from|merge\s+into)|\.(?:save\w*|insert\w*|delete\w*|update\w*|setStatus|setState|commit|persist|flush|bulk_create|add_all)\s*\(|(?:session|repository|dao)\.add\s*\(|\.(?:state|status)\s*=[^=]"),
 "log": ("日志事件", r"\b(?:log|logger|logging|LOG\w*)\.(?:trace|debug|info|warn(?:ing)?|error|severe|exception|critical|fatal|log)\s*\("),
 "failure": ("异常路径", r"\b(?:catch\s*\(|except(?:\s|:)|throw\s+|raise\b|onError|ExceptionHandler|errorhandler|retry\w*\s*\()"),
 "early": ("返回或中止分支", r"\b(?:return|continue|break|abort|reject)\b"),
 "ui": ("用户交互或提示", r"menuItem|routerLink|showMessage|alert\(|toast\.|gettext\(|i18n\.|messageSource|userMessage|errorMessage|\b(?:menu|sidebar|button)\b|<template|<route|<(?:el-|a-)?button"),
 "shared": ("公共组件或策略", r"@(?:ControllerAdvice|RestControllerAdvice|Aspect|Around|Before|AfterReturning|Pointcut|ExceptionHandler|Configuration|Bean)\b|Interceptor\b|Filter\b|Middleware\b|SecurityFilterChain|OncePerRequestFilter|@app\.middleware|DefaultPolicy"),
 "credential": ("凭据引用", r"password|passphrase|privateKey|credential|secret|accessToken|api[_-]?key|authorization"),
 "account": ("账号与权限操作", r"login|logout|sign[_-]?(?:in|out)|resetPassword|changePassword|grantRole|revokeRole|changePermission"),
 "auth": ("授权约束", r"PreAuthorize|RolesAllowed|permission_required|isAuthenticated|authenticated\(|SecurityFilterChain|login_required"),
 "audit": ("操作审计", r"@(?:\w+\.)*(?:Audit\w*|OperationLog|OpLog)\b|audit(?:log|sink|Service)?\.(?:record|write|save|publish|emit|log)|@annotation\(\w*Audit"),
 "time": ("时区或日历时间", r"timezone|ZoneId|ZoneInfo|zonedDateTime|localdate|instant\.|datetime\.|timedelta|utcoffset|systemDefault\("),
 "validation": ("校验约束", r"@(?:Valid|Validated|NotNull|NotBlank|Size|Min|Max|Pattern)\b|\b(?:validate|validator|check_input|Field)\w*\s*\("),
 "command": ("进程调用", r"ProcessBuilder|Runtime\.getRuntime\(\)\.exec|subprocess\.|os\.system"),
 "configAction": ("运行时配置变更",r"(?:update|set|delete|add|change)(?:Config|Settings?|Policies|Permission)|(?:start|stop|pause|resume)Job"),
 "logconfig": ("日志配置", r"logging\.level|logback|log4j|logging\.config|logging\.basicConfig|<root\s+level|RollingFile|retentionDays|maxHistory|RotatingFileHandler")
}
LABELS = {k:v[0] for k,v in SIGNS.items()}
LABELS.update(removed="原有逻辑或约束移除候选",migration="迁移脚本",deploy="部署或运行参数",
              resource="语言资源",config="配置键或默认值",caller="调用已变化的公共实现",bypass="存量入口回查")
PATTERNS = [(k,re.compile(v,re.I)) for k,(_,v) in SIGNS.items()]
TEST = re.compile(r"(?:^|/)(?:tests?|testdata|mocks?|fixtures?|target|build|generated(?:-sources)?|vendor|node_modules|third_party|\.venv|dist)(?:/|$)|(?:^|/)(?:test_.*|.*_test)\.py$|(?:Test|Tests|TestCase|IT)\.java$",re.I)
KEY = re.compile(r"""^\s*["']?([A-Za-z_][\w.-]{0,95})["']?\s*[:=]""")
JAVA_CMT = re.compile(r'"""[\s\S]*?(?:"""|\Z)|"(?:\\.|[^"\\\r\n])*"|\'(?:\\.|[^\'\\\r\n])*\'|//[^\r\n]*|/\*[\s\S]*?(?:\*/|\Z)')
ENTRY = {"api","schedule","async","message","audit","account","configAction"}
COMMON = re.compile(r"@(?:ControllerAdvice|RestControllerAdvice|Aspect|Around|PreAuthorize|ExceptionHandler)|SecurityFilterChain|Interceptor|Middleware|Filter\b|@app\.middleware|@app\.exception_handler|basicConfig\(|logging\.level|setLevel\(|logging\.config|<logger\s+name|<root\s+level|@EnableAspectJAutoProxy|@SpringBootApplication|@Retention\s*\(|@ComponentScan|@EnableAutoConfiguration|class\s+\w*(?:HttpClient|SftpClient|Repository|Gateway)\b",re.I)

def stable(prefix,*parts):
    return prefix+"-"+hashlib.sha256("\x1f".join(str(p) for p in parts).encode("utf-8","replace")).hexdigest()[:12]

def language(path):
    p=path.lower()
    if p.endswith(".java"): return "java"
    if p.endswith(".py"): return "python"
    if p.endswith((".sql",".ddl")): return "sql"
    if p.endswith((".ts",".tsx",".js",".jsx",".vue",".html",".htm",".svelte")): return "web"
    if p.endswith((".properties",".ini",".xml",".yml",".yaml",".conf",".toml",".json",".cfg",".env",".cfg",".logrotate")) or "dockerfile" in p: return "config"
    return "other"

def clear_comments(text,lang):
    if lang=="python":
        lines=text.splitlines()
        try:
            for t in tokenize.generate_tokens(io.StringIO(text).readline):
                if t.type==tokenize.COMMENT:
                    lines[t.start[0]-1]=lines[t.start[0]-1][:t.start[1]]
        except (tokenize.TokenError,IndentationError,SyntaxError,IndexError,ValueError): pass
        return lines
    if lang in ("java","web"):
        return JAVA_CMT.sub(lambda m:"\n"*m[0].count("\n") if m[0].startswith(("//","/*")) else m[0],text).splitlines()
    text=re.sub(r"<!--[\s\S]*?-->",lambda m:"\n"*m[0].count("\n"),text)
    return ["" if line.lstrip().startswith(("#","--","!","//")) else line for line in text.splitlines()]

# HTTP/DTO status is not evidence of persistence. Keep other writes on the same line.
RESPONSE_STATUS = re.compile(
    r"\b(?:\w*(?:response|resp|rsp|result|reply)|res)(?:\s*\(\s*\))?\s*\.\s*"
    r"(?:set(?:Status|State)\s*\(|(?:status|state)\s*=[^=])", re.I)


def signal_text(text, fact):
    if fact == "write":
        return RESPONSE_STATUS.sub(" ", text)
    if fact == "message":
        return JAVA_CMT.sub(" ", text)
    return text


def labels(path,lang,lines):
    text="\n".join(lines)
    facts={k for k,rx in PATTERNS if rx.search(signal_text(text,k))}
    p=path.lower()
    if lang=="config":
        if re.search(r"messages?|/i18n/|/locale/|/locales/|[_./-](?:zh|en)(?:\.|[-_])",p):
            return {"resource"}
        if re.search(r"(?:^|/)(?:(?:application|settings|bootstrap|config|server|logging|logback|log4j|values|deploy|docker|compose|helm|k8s|service|prod|app)[\w.-]*|.*\.properties)$",p) or facts & {"address","external","time","credential","schedule","logconfig","file"}:
            facts.add("config")
        if re.search("dockerfile|compose|deploy|/k8s/|values\\.ya?ml|/helm/",p) or re.search(r"(?:apiVersion|containers|replicas|resources|volumes)\s*:",text):
            facts.add("deploy")
        if re.search(r"(?:^|[._-])log(?:back|4j2?|ging|rotate)?(?:[._-]|$)",PurePosixPath(p).name): facts.add("logconfig")
        facts -= {"early","api","audit","failure","account","message","third","write","query","async","log","file","external"}
        if re.search(r"(?:sftp|ssh|ftp|http|rpc)",text,re.I) and "address" in facts:
            facts.add("address")
    if re.search(r"(?:^|/)(?:migrations?/|changelog|v\d[\w.]*__|liquibase|flyway)",p): facts.add("migration")
    if lang=="web" or p.endswith((".jsp",".ftl")): facts.add("ui")
    if lang=="sql":
        facts&={"schema","migration","write","query","address","validation","batch","credential","file"}
    if p.endswith((".proto",".thrift",".graphql",".avsc",".gql")): facts.add("api")
    if p.endswith((".po",".resx")): facts.add("resource")
    if p.endswith((".service",".tf",".tfvars",".hcl")): facts.add("deploy")
    if lang in ("java","python"):
        if not re.search(r"\b(?:except|catch|onError|ExceptionHandler|errorhandler|retry\w*)\b",text,re.I):
            facts.discard("failure")
        if not re.search(r"\b(?:return|abort|reject|continue|break)\b[\s\S]*?(?:[;\n][^}\n]*[a-zA-Z]|[;\n]\s*\w+)",text):
            facts.discard("early")
    if lang in ("java","python") and not re.search(r"\b(if|except|catch|else|switch|case|while|for|try)\b",text):
        facts.discard("early")
    return facts

class Unit:
    def __init__(self, source, symbol, numbers):
        self.file=source
        self.path=source.path
        self.symbol=symbol
        self.lang=source.lang
        self.numbers=numbers
        self.line=numbers[0] if numbers else 1
        self.lines=[source.lines[i-1] for i in numbers]
        self.text="\n".join(self.lines)
        self.facts=labels(self.path,self.lang,self.lines) if self.text.strip() else set()
        if symbol=="<file>" and self.lang in ("python","java"):
            if self.lang=="java" and not re.search(r"[.=]\s*\w+\s*\(|@(?:Value|Bean|FeignClient|Scheduled)",self.text):
                self.facts -= {"external","file","query","batch","async","schedule","command","log","failure","third","early"}
            if self.lang=="python" and all(not x.strip() or x.strip().startswith(("from ","import ","class ")) for x in self.lines):
                self.facts.clear()
    def first(self,rx,default=None):
        if isinstance(rx,str): rx=re.compile(rx,re.I)
        return next((i for i,line in zip(self.numbers,self.lines) if rx.search(line)),default)
    def actual(self, changed=None):
        if self.lang == "java" and self.symbol == "<file>":
            # For whole-file evidence, prefer the model declaration even with multiline annotations.
            name = re.escape(PurePosixPath(self.path).stem)
            pattern = re.compile(r"\b(?:class|record|enum|interface)\s+" + name + r"(?![\w$])")
            for i, raw in zip(self.numbers, self.lines):
                if (changed is None or i in changed) and pattern.search(JAVA_CMT.sub(" ",raw)):
                    return i
        fallback = None
        for i,line in zip(self.numbers,self.lines):
            if changed is not None and i not in changed:
                continue
            code = line.strip()
            if not code or not code.strip("{};"):
                continue
            if fallback is None:
                fallback = i
            if self.lang in ("java","python") and (
                    code.startswith(("@","package ","import ","from ","class ","def ","async def "))
                    or (self.lang == "java" and code.endswith("{") and ";" not in code)):
                continue
            return i
        return fallback if changed is not None else fallback or self.line

    def fact_line(self,fact):
        if fact in SIGNS:
            rx = re.compile(SIGNS[fact][1],re.I)
            for i,line in zip(self.numbers,self.lines):
                if rx.search(signal_text(line,fact)):
                    return i
        return self.actual()

class Source:
    def __init__(self,path,text,version):
        self.path=path
        self.version=version
        self.lang=language(path)
        self.lines=clear_comments(text,self.lang)
        self.text="\n".join(self.lines)
        self.package=""
        self.degraded=None
        self.by_symbol={}
        self.owner={}
        if self.lang=="java":
            package=re.search(r"\bpackage\s+([\w.]+)\s*;",self.text)
            if package: self.package=package[1]
        try:
            spans=list(_python(text) if self.lang=="python" else _java(text) if self.lang=="java" else [])
        except (SyntaxError,ValueError,OverflowError,RecursionError,IndexError):
            self.degraded="语法不完整，使用文件级证据"
            spans=[]
        if self.lang=="java" and not spans and "(" in self.text:
            self.degraded="Java 词法未定位方法，按文件核对"
        counts=Counter(n for a,b,n in spans)
        methods=defaultdict(list)
        for start,end,name in sorted(spans,key=lambda x:x[1]-x[0],reverse=True):
            symbol=(name+"@"+str(start) if counts[name]>1 else name)
            for line in range(start,min(len(self.lines),end)+1):
                if line in self.owner and self.lang=="java":
                    self.degraded="同一行有多个 Java 声明，按文件复核"
                    self.owner[line]="<file>"
                else:
                    self.owner[line]=symbol
        for i in range(1,len(self.lines)+1):
            methods[self.owner.get(i,"<file>")].append(i)
        for symbol,indices in methods.items():
            self.by_symbol[symbol]=Unit(self,symbol,indices)
    def first(self,rx):
        return next((i for i,line in enumerate(self.lines,1) if re.search(rx,line,re.I)),None)
    def key(self,i):
        if self.lang!="config" or not 0<i<=len(self.lines): return ""
        m=KEY.match(self.lines[i-1])
        return m[1] if m and not re.search(r"[a-f\d]{16,}|[A-Za-z\d_-]{44,}",m[1]) else ""

class Snapshot:
    """Lazy per-file parser. Candidate context is kept separate from binding evidence."""
    def __init__(self,files,version,dimensions):
        self.files=files
        self.version=version
        self.opened={}
        self.dimensions=dimensions
        self.common=[]
        self.loaders=[]
        self.annotations={}
        self.aspects=[]
        self.thresholds=[]
        self.overrides=[]
        self.type_index=defaultdict(list)
        self._fields={}
        for p,text in files.items():
            if TEST.search(p): continue
            if p.endswith(".java"): self.type_index[PurePosixPath(p).stem].append(p)
            if p.endswith(".py"): self.type_index[PurePosixPath(p).stem].append(p)
            if not dimensions & {"audit","diagnosis","security","reliability","performance","evolution","operations"}: continue
            if not COMMON.search(text): continue
            f=self.get(p)
            if not COMMON.search(f.text): continue
            self.common.append(f)
            if "audit" in dimensions and f.lang=="java":
                if "@Aspect" in f.text: self.aspects.append(f)
                if "@SpringBootApplication" in f.text or "@ComponentScan" in f.text: self.loaders.append(f)
                for typ in re.findall(r"@interface\s+(\w+)",f.text): self.annotations[typ]=f
            if "diagnosis" in dimensions:
                for i,line in enumerate(f.lines,1):
                    match=re.search(r"""(?:logging\.level\.root\s*[:=]\s*|<root\s+level\s*=\s*["']|basicConfig\s*\(.*?level\s*=\s*(?:logging\.)?)(TRACE|DEBUG|INFO|WARN(?:ING)?|ERROR|OFF|CRITICAL|FATAL)\b""",line,re.I)
                    if match and not re.search("test|local|dev",PurePosixPath(p).name,re.I):
                        self.thresholds.append((f,i,match[1].upper()))
                    elif re.search(r"logging\.level\.|<logger\s+name|setLevel\(|springProfile|logging\.config",line,re.I):
                        self.overrides.append((f,i))
    def get(self,p):
        if p not in self.files or TEST.search(p): return None
        if p not in self.opened: self.opened[p]=Source(p,self.files[p],self.version)
        return self.opened[p]
    def children(self,u):
        if not u or u.lang not in ("java","python"): return []
        # Only same-language explicit owners. Ambiguous overloads are skipped.
        calls=[]
        local={s.rsplit(".",1)[-1]:v for s,v in u.file.by_symbol.items()
               if s.rpartition(".")[0]==u.symbol.rpartition(".")[0] and "@" not in s}
        for name in re.findall(r"(?<![\w.])(?:self\.|this\.)?(\w+)\s*\(",u.text):
            if name in local and local[name] is not u: calls.append(local[name])
        if u.lang=="java":
            if u.path not in self._fields:
                self._fields[u.path]={var:typ for typ,var in re.findall(r"\b([A-Z]\w+)\s+(\w+)\s*(?=[;=,)])",u.file.text)}
            fields=self._fields[u.path]
            for var,meth in re.findall(r"\b(\w+)\.(\w+)\s*\(",u.text):
                typ=fields.get(var,var if var[:1].isupper() else None)
                paths=self.type_index.get(typ,[])
                if len(paths)!=1 or not paths[0].endswith(".java"): continue
                f=self.get(paths[0])
                if f.package!=u.file.package and f"import {f.package}.{typ};" not in u.file.text: continue
                child=f.by_symbol.get(typ+"."+meth)
                if child and child is not u: calls.append(child)
        else:
            for module,meth in re.findall(r"(?m)^\s*from\s+([\w.]+)\s+import\s+(\w+)\b",u.file.text):
                paths=self.type_index.get(module.split(".")[-1],[])
                if len(paths)!=1 or not paths[0].endswith(".py") or not re.search(r"(?<![\w.])"+re.escape(meth)+r"\s*\(",u.text): continue
                if not ("/"+paths[0]).endswith("/"+module.strip(".").replace(".","/")+".py"): continue
                child=self.get(paths[0]).by_symbol.get(meth)
                if child and child is not u: calls.append(child)
        return list(dict.fromkeys(calls))
