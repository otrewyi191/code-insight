"""Java evidence extractor. Lexical heuristics only; no build, reflection or imports of target code."""
from bisect import bisect_right
import re

# Exclude comments, text blocks and literals from structural analysis (including braces).
_TOKEN = re.compile(r'//[^\r\n]*|/\*[\s\S]*?(?:\*/|\Z)|"""[\s\S]*?(?:"""|\Z)|'
                    r'"(?:\\.|[^"\\\r\n])*"|\'(?:\\.|[^\'\\\r\n])*\'|[\w$]+|[^\s]')
_IDENT = re.compile(r'(?:[^\W\d]|\$)[\w$]*\Z')
_MAP = {'GetMapping':'GET', 'PostMapping':'POST', 'PutMapping':'PUT', 'PatchMapping':'PATCH',
        'DeleteMapping':'DELETE', 'RequestMapping':'ANY', 'GetExchange':'GET',
        'PostExchange':'POST', 'PutExchange':'PUT', 'PatchExchange':'PATCH',
        'DeleteExchange':'DELETE', 'HttpExchange':'ANY', 'GET':'GET', 'POST':'POST',
        'PUT':'PUT', 'PATCH':'PATCH', 'DELETE':'DELETE', 'HEAD':'HEAD', 'OPTIONS':'OPTIONS'}
_HTTP = {'getForObject':'GET','getForEntity':'GET','postForObject':'POST','postForEntity':'POST',
         'postForLocation':'POST','patchForObject':'PATCH','exchange':'ANY'}
_MOD = set('public private protected abstract static final strictfp native transient synchronized volatile default sealed non'.split())
_CONTROLS = set('if else for while do switch case try catch return throw new synchronized super this assert yield'.split())
_RULES = {
    '事务与并发': 'Transactional TransactionalEventListener Lock Version Isolation synchronized lock tryLock unlock compareAndSet',
    '重试与补偿': 'Retry Retryable Recover Backoff RetryTemplate retry retryWhen retryOnException',
    '限流与隔离': 'RateLimiter Bulkhead RateLimit SentinelResource RequestRateLimiter acquire tryAcquire',
    '超时与熔断': 'TimeLimiter CircuitBreaker HystrixCommand Timeout timeout orTimeout completeOnTimeout setReadTimeout setConnectTimeout connectTimeout readTimeout callTimeout',
    '权限控制': 'Secured PreAuthorize PostAuthorize RolesAllowed RequiresPermissions RequiresRoles PermitAll DenyAll',
    '输入校验': 'Validated Valid NotNull NotBlank NotEmpty Size Pattern Min Max Positive Email',
    '异步与线程池': 'Async EnableAsync ThreadPoolExecutor ThreadPoolTaskExecutor newFixedThreadPool newSingleThreadExecutor newCachedThreadPool runAsync supplyAsync',
    '缓存与幂等': 'Cacheable CacheEvict CachePut Idempotent putIfAbsent setIfAbsent',
    '诊断与监控': 'Timed Counted Observed MeterRegistry recordException incrementCounter Slf4j Log4j2',
    '生命周期': 'PostConstruct PreDestroy HealthIndicator EventListener ConditionalOnProperty',
}
_TAG = {tag:key for key,words in _RULES.items() for tag in words.split()}
_EVENTS = set('KafkaListener RabbitListener JmsListener RocketMQMessageListener PulsarListener SqsListener StreamListener EventListener TransactionalEventListener KafkaHandler RabbitHandler'.split())
_JOBS = set('Scheduled Schedules XxlJob SchedulerLock QuartzJobBean'.split())


def _route(value):
    """Expose only a path template, never the authority, query string, headers or request body."""
    if value == '?':
        return '/{dynamic}'
    if not value:
        return ''
    value = re.sub(r'\$\{[^}]*\}|#\{[^}]*\}', '{dynamic}', value)
    value = re.sub(r'^(?:[a-zA-Z]+:)?//[^/]*', '', value)
    value = re.split(r'[?#;\s]', value, 1)[0]
    if not re.fullmatch(r'[\w./{}*~:$%-]*', value):
        return '/{dynamic}'
    output = []
    hide = False
    for part in value.lstrip('/').split('/')[:40]:
        if hide or len(part) > 45 or re.search(r'[a-fA-F0-9]{16,}|\d{7,}|%', part):
            output.append('{redacted}')
        else:
            output.append(part)
        hide = bool(re.fullmatch(r'(?i)password|passwd|secret|token|access[_-]?token|api[_-]?key|private[_-]?key|auth[_-]?token|bearer|signature|access[_-]?key',part))
    return ('/' + '/'.join(output))[:400]


def _groups(words):
    """Split comma lists while retaining annotation arrays and generic parameters."""
    start = depth = 0
    for i, word in enumerate(words):
        if word in ('(', '{', '[', '<'):
            depth += 1
        elif word in (')', '}', ']', '>'):
            depth = max(0, depth-1)
        elif word == ',' and depth == 0:
            yield words[start:i]
            start = i+1
    if start < len(words):
        yield words[start:]


def _values(args, *keys):
    for part in _groups(args):
        if len(part) > 1 and part[1] == '=':
            key, part = part[0], part[2:]
        else:
            key = 'value'
        if key not in keys:
            continue
        if part and part[0] == '{':
            return list(_groups(part[1:-1]))
        return [part]
    return []


def _literal(words):
    if not words:
        return ''
    if len(words) == 1 and words[0].startswith('"'):
        return words[0][1:-1]
    return '?'


def _paths(args, *keys):
    return list(dict.fromkeys(_route(_literal(v)) for v in _values(args, *keys))) or ['']


def _verbs(name, args):
    if _MAP[name] != 'ANY':
        return [_MAP[name]]
    return [v[-1].strip('"') for v in _values(args, 'method')
            if v and v[-1].strip('"') in _MAP.values()] or ['ANY']


def _bases(head):
    result = []
    depth = 0
    wanted = False
    for i, token in enumerate(head):
        if token == '<':
            depth += 1
        elif token == '>':
            depth = max(0, depth-1)
        elif depth == 0:
            if token in ('extends', 'implements'):
                wanted = True
            elif token == 'permits':
                break
            elif wanted and _IDENT.match(token) and head[i+1:i+2] != ['.']:
                result.append(token)
    return result


def scan(path: str, text: str) -> list[dict]:
    """Return per-file candidates. The caller owns file selection, evidence IDs and scope."""
    tokens, linenos, output, seen = [], [], [], set()
    newlines = [i for i, c in enumerate(text) if c == '\n']
    for m in _TOKEN.finditer(text):
        if not m.group().startswith(('/*','//')):
            tokens.append(m.group())
            linenos.append(1 + bisect_right(newlines, m.start()))
    count = len(tokens)
    if not count:
        return []
    tokens += [''] * 4
    closing = {'(':')', '[':']', '{':'}'}
    pairs, stack = {}, []
    for i, word in enumerate(tokens):
        if word in closing:
            stack.append(i)
        elif stack and word == closing[tokens[stack[-1]]]:
            pairs[stack.pop()] = i

    def emit(kind, name, pos, owner, detail, **fields):
        if not name:
            return
        line = linenos[min(pos,count-1)]
        name, owner, detail = name[:240], owner[:240], detail[:480]
        key = kind, name, line, owner, detail
        if key not in seen:
            seen.add(key)
            output.append(dict(kind=kind,name=name,line=line,owner=owner,detail=detail,**fields))

    def annotation(pos, limit):
        a = pos + 1
        while a + 2 < limit and tokens[a+1] == '.':
            a += 2
        nxt = a + 1
        args = []
        if tokens[nxt] == '(' and nxt in pairs:
            args = tokens[nxt+1:pairs[nxt]]
            nxt = pairs[nxt]+1
        return (tokens[a], args, pos), nxt

    def sql(words, at, owner):
        for word in words:
            if not word.startswith('"'):
                continue
            for tab in re.finditer(r'(?i)\b(from|join|update|into|delete\s+from)\s+[`"]?([\w$]+(?:\.[\w$]+)?)\b', word):
                if tab[2].upper() not in ('SELECT','SET','WHERE'):
                    emit('table', tab[2], at, owner, 'SQL 表引用候选 · '+tab[1].upper())

    def meta(annotations, owner, cls, field=None):
        for tag, args, at in annotations:
            if tag in _TAG:
                emit('dfx', tag, at, owner, _TAG[tag]+' · 注解候选')
            if tag in _JOBS:
                emit('job', owner, at, owner, '定时调度 · @'+tag)
            if tag in _EVENTS:
                emit('event', owner, at, owner, '事件或消息监听 · @'+tag)
            if tag in ('Test','ParameterizedTest','RepeatedTest','TestFactory','TestTemplate'):
                emit('test', owner, at, owner, '测试定义 · @'+tag)
            if tag in ('ExceptionHandler','ResponseStatus','RestControllerAdvice','ControllerAdvice'):
                matches = [v for v in args if re.match(r'\w+(?:Exception|Error)$',v)]
                for val in matches or [tag]:
                    emit('exception', val, at, owner, '异常处理或状态映射 · @'+tag)
            if tag in ('Entity','Table','TableName','Document','CollectionTable','JoinTable','SecondaryTable'):
                vals = _values(args,'name','value','collection')
                # @Entity(name=...) names the entity, not necessarily the physical table.
                val = _literal(vals[0]) if vals and tag != 'Entity' else ''
                if re.fullmatch(r'[\w$.]+', val):
                    emit('table', val, at, owner, '显式映射 · @'+tag+'，物理约束仍需 DDL 核对')
                elif tag != 'Entity' or not any(t[0] in ('Table','TableName') for t in annotations):
                    emit('table', cls, at, owner, '逻辑实体 · @'+tag+'，物理表名待核对')
            if tag in ('Select','Update','Insert','Delete','Query'):
                sql(args, at, owner)
            if tag in ('FeignClient','Mapper','Repository','HttpExchange','Service','Component'):
                emit('dependency', cls, at, owner, '组件角色 · @'+tag)
            if field and tag in ('Column','TableField','JoinColumn','Id','EmbeddedId','TableId','ManyToOne','OneToOne','OneToMany','ManyToMany','Version'):
                vals = _values(args, 'value','name')
                col = _literal(vals[0]) if vals else ''
                suffix = ' → '+col if re.fullmatch(r'[\w$]+', col) else ''
                emit('field', field, at, owner, '映射 · @'+tag+suffix)

    def parameters(p, q, owner, record=False):
        """Strip annotations and their literal values before constructing signatures."""
        fields = []
        start = p+1
        for group in _groups(tokens[p+1:q]):
            stop = start+len(group)
            j, kept, roles, annotations = start, [], [], []
            while j < stop:
                if tokens[j] == '@':
                    a, j = annotation(j, stop)
                    annotations.append(a)
                    if a[0] in ('PathVariable','RequestParam','RequestBody','RequestHeader','RequestPart',
                                'CookieValue','ModelAttribute','Param','PathParam','QueryParam','HeaderParam'):
                        roles.append('@'+a[0])
                    continue
                if tokens[j] not in _MOD and (_IDENT.match(tokens[j]) or tokens[j] in ('<','>','[',']',',','?','.')):
                    kept.append(tokens[j])
                j += 1
            if len(kept) >= 2 and _IDENT.match(kept[-1]):
                name = kept[-1]
                typ = ''.join(kept[:-1])[:110]
                fields.append(' '.join(roles+[typ,name]))
                if record:
                    emit('field', name, start, owner, 'record 分量 · '+typ)
                meta(annotations,owner,owner.split('.')[0],name if record else None)
            start = stop+1
        return fields

    def body(start, end, owner):
        for i in range(start, end):
            t = tokens[i]
            if t == 'throw':
                j = i+2 if tokens[i+1] == 'new' else i+1
                while j+2 < end and tokens[j+1] == '.' and _IDENT.match(tokens[j+2]):
                    j += 2
                emit('exception',tokens[j] if _IDENT.match(tokens[j]) else 'throw',i,owner,'显式抛出')
            if t == 'catch' and i+1 in pairs:
                types = [w for w in tokens[i+2:pairs[i+1]-1] if _IDENT.match(w) and w != 'final']
                for et in types:
                    if et[0].isupper():
                        emit('exception',et,i,owner,'捕获异常')
            if t == 'synchronized':
                emit('dfx', t, i, owner, _TAG[t])
            if not (_IDENT.match(t) and tokens[i+1] == '(' and i+1 in pairs):
                continue
            if t in _CONTROLS or tokens[i-1] == '@':
                continue
            obj = tokens[i-2] if i >= 2 and tokens[i-1] == '.' and _IDENT.match(tokens[i-2]) else ''
            call = (obj+'.' if obj else '')+t
            if t in _TAG:
                emit('dfx',t,i,owner,_TAG[t]+' · 调用候选')
            if obj.lower() in ('log','logger','logging') and t in ('trace','debug','info','warn','error','fatal'):
                emit('dfx',call,i,owner,'日志级别调用')
                continue
            if tokens[i-1] != 'new':
                emit('call',call,i,owner,'调用候选')
            if t in ('convertAndSend','send','sendAsync','publishEvent','publish','sendMessage','acknowledge','basicAck','basicNack'):
                emit('event', call, i, owner, '消息发布或确认候选')
            if t in ('execute','query','update','prepareStatement','createNativeQuery','createQuery','executeQuery','executeUpdate'):
                sql(tokens[i+2:pairs[i+1]],i,owner)
            if t in _HTTP or t == 'uri' or (t in ('get','post','put','delete','patch') and re.search(r'client|http|rest',obj,re.I)):
                a = tokens[i+2:pairs[i+1]]
                if not a and t != 'exchange':
                    continue
                verb = _HTTP.get(t, t.upper() if t != 'uri' else 'ANY')
                if t == 'exchange':
                    verb = next((w for w in a if w in _MAP.values()),'ANY')
                elif t == 'uri':
                    verb = next((w.upper() for w in reversed(tokens[max(start,i-12):i]) if w in ('post','get','put','patch','delete')),'ANY')
                v = _literal(next(_groups(a), []))
                if v == '?' and '+' in a:
                    # Preserve a literal suffix for manual correlation without resolving runtime hosts.
                    parts = next(_groups(a), [])
                    if len(parts) >= 3 and parts[-2] == '+' and parts[-1].startswith('"/'):
                        v = '/{dynamic}'+parts[-1][1:-1]
                    elif len(parts) >= 3 and parts[1] == '+' and parts[0].startswith('"/'):
                        v = parts[0][1:-1]+'{dynamic}'
                if v not in ('','?') and not re.match(r'(?:https?://|/|\$\{)',v):
                    v = '?'
                route = _route(v or '?')
                emit('external',call,i,owner,'HTTP 调用候选 · '+verb+' '+route,verb=verb,route=route)

    def declarations(start, end, cls='', class_anns=None, depth=0):
        if depth > 40:
            return
        class_anns = class_anns or []
        ca = {t:a for t,a,_ in class_anns}
        feign = 'FeignClient' in ca or 'HttpExchange' in ca
        prefixes = _paths(ca.get('FeignClient',[]),'path')
        for key in ('RequestMapping','HttpExchange','Path'):
            if key in ca:
                prefixes = [a.rstrip('/')+b for a in prefixes for b in _paths(ca[key],'value','url','path')]
        i = start
        while i < end:
            if tokens[i] == ';':
                i += 1
                continue
            annotations, header = [], []
            param = None
            initialized = False
            while i < end:
                w = tokens[i]
                if w == '@' and tokens[i+1] != 'interface' and not initialized:
                    a, i = annotation(i,end)
                    annotations.append(a)
                    continue
                if w == '=':
                    initialized = True
                if w in (';','{') and not (w == '{' and initialized and i in pairs):
                    break
                if w in closing and i in pairs:
                    if w == '(' and not initialized and param is None and header:
                        param = (header[-1], i, pairs[i])
                    i = pairs[i]+1
                    continue
                if not initialized:
                    header.append(i)
                i += 1
            head = [tokens[p] for p in header]
            first = i
            last = pairs.get(i, end) if tokens[i] == '{' else i
            i = last + 1
            if not head:
                if cls and first < last:
                    body(first+1,last,cls)
                continue
            key = next((j for j,w in enumerate(head) if w in ('interface','class','enum','record') and j+1 < len(head) and _IDENT.match(head[j+1])),None)
            if key is not None:
                name = head[key+1]
                bases = _bases(head[key+2:])
                typ = head[key] + (' · 继承或实现 '+', '.join(bases) if bases else '')
                emit('type',name,header[key+1],cls or name,typ,bases=bases)
                meta(annotations,name,name)
                if head[key] == 'record' and param is not None:
                    parameters(param[1],param[2],name,record=True)
                if first < last:
                    declarations(first+1,last,name,annotations,depth+1)
                continue
            if not cls:
                if head[0] == 'import':
                    ref = ''.join(w for w in head[1:] if w != 'static' and (_IDENT.match(w) or w in ('.','*')))
                    emit('dependency',ref,header[0],'','Java 导入')
                continue
            if param is None:
                words = [w for w in head if w not in _MOD]
                if len(words) >= 2 and _IDENT.match(words[-1]):
                    field = words[-1]
                    names = [w for w in words[:-1] if _IDENT.match(w)]
                    if names:
                        emit('field',field,header[-1],cls,'字段类型 · '+names[0])
                        if names[0][0].isupper() and names[0] not in ('String','Integer','Long','Boolean','Double','Float','Short'):
                            emit('dependency',names[0],header[-1],cls,'字段持有 · '+field)
                    meta(annotations, cls, cls, field)
                continue
            at, p, q = param
            name = tokens[at]
            if not _IDENT.match(name):
                continue
            owner = cls+'.'+name
            params = parameters(p,q,owner)
            signature = '('+', '.join(params)+')'
            if name != cls:
                returns = ''.join(t for t in (tokens[j] for j in header if j < at) if t not in _MOD and
                                  (_IDENT.match(t) or t in ('<','>','[',']',',','?','.')))
                if returns:
                    signature += ' → '+returns[:110]
            emit('method',name,at,cls,('构造方法 ' if name == cls else '方法 ')+name+signature[:460])
            if name == 'main' and 'static' in head:
                emit('job', owner, at, owner,'应用入口 main')
            if 'synchronized' in head:
                emit('dfx','synchronized',at,owner,_TAG['synchronized'])
            if 'throws' in head:
                for et in head[head.index('throws')+1:]:
                    if _IDENT.match(et) and et[0].isupper():
                        emit('exception', et, at, owner, '声明抛出')
            meta(annotations,owner,cls)
            anns = {t:a for t,a,_ in annotations}
            for tag,args,pos in annotations:
                if tag == 'RequestLine':
                    raw = _values(args,'value')
                    parts = _literal(raw[0]).split() if raw else []
                    if len(parts) >= 2 and parts[0] in _MAP.values():
                        verb,route = parts[0],_route(parts[1])
                        emit('external',name,pos,owner,'Feign 请求行候选 · '+verb+' '+route,verb=verb,route=route)
                if tag not in _MAP:
                    continue
                paths = _paths(anns.get('Path',args),'value','path','url')
                verbs = _verbs(tag,args)
                if verbs == ['ANY'] and 'RequestMapping' in ca:
                    verbs = _verbs('RequestMapping',ca['RequestMapping'])
                for prefix in prefixes:
                    for suffix in paths:
                        route = (prefix.rstrip('/') + suffix) or '/'
                        for verb in verbs:
                            k = 'external' if feign or tag.endswith('Exchange') else 'endpoint'
                            emit(k,name,pos,owner,'HTTP 映射候选 · @'+tag+' '+verb+' '+route,verb=verb,route=route)
            if first < last:
                body(first+1,last,owner)

    declarations(0,count)
    return sorted(output,key=lambda row:row['line'])
