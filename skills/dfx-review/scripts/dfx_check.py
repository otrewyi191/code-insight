"""Evidence-backed subchecks. Static matches never prove a runtime policy."""
import re
from collections import defaultdict
from dfx_index import stable

OK,PARTIAL,FAIL,NO,UNKNOWN="已满足","部分满足","未满足","不适用","证据不足，待确认"
STATUSES=[OK,PARTIAL,FAIL,NO,UNKNOWN]
MANAGED=r"@(?:Component|RestController|Service|Controller|Repository|Configuration)\b"
SINK=r"\b(?:audit(?:Service|Log|Logger|Sink|Writer|Repository)?|operationLog)\s*\.\s*(?:save|write|emit|log|record|append|publish)\s*\("
CUT=re.compile(r'@Around\s*\(\s*"\s*@annotation\s*\(\s*([\w.]+)\s*\)\s*"\s*\)')
LEVELS={"TRACE":0,"DEBUG":1,"INFO":2,"WARN":3,"WARNING":3,"ERROR":4,"EXCEPTION":4,"SEVERE":4,"CRITICAL":5,"FATAL":5,"OFF":6}
LOG=re.compile(r"\b(?:log|logger|logging)\.(trace|debug|info|warn(?:ing)?|error|exception|critical|fatal|severe)\s*\(",re.I)
FALLBACK={
 "DFX-SEC-002":r"SecurityFilterChain|@PreAuthorize|Interceptor|Middleware",
 "DFX-SEC-007":r"SecurityFilterChain|@ControllerAdvice|@RestControllerAdvice|Middleware",
 "DFX-REL-002":r"(?:client|gateway)|retry|timeout",
 "DFX-REL-003":r"Repository|transaction",
 "DFX-LOG-002":r"@ExceptionHandler|@ControllerAdvice|@RestControllerAdvice|exception_handler|Middleware",
 "DFX-AUD-002":r"@Aspect|Interceptor|Filter|Middleware",
}

class Evidence:
    def __init__(self,ctx):
        self.ctx=ctx
        self.records={}
    def point(self,f,line,label,symbol=None):
        line=line or 1
        repo=self.ctx["repo"]
        symbol=symbol or f.owner.get(line,"<file>")
        key=f.key(line)
        if re.search("password|secret|token|private|passwd|credential|api.?key",key,re.I):
            key="受保护键"
        side="base" if f.version==self.ctx.get("base") else "target"
        eid=stable(str(repo)+"-E",f.path,f.version,line,symbol)
        e=self.records.setdefault(eid,dict(id=eid,path=f.path,line=line,symbol=symbol,version=f.version,
                                          repo=repo,side=side,config_key=key,observations=[]))
        if label not in e["observations"]: e["observations"].append(label)
        return eid
    def unit(self,u,label,line=None):
        return self.point(u.file,line or u.actual(),label,u.symbol)

def assess(status=UNKNOWN,note="缺少可证明路径覆盖的材料。",support=(),counter=(),context=()):
    return dict(status=status,observed_control=note,support_ids=list(dict.fromkeys(support)),
                counter_ids=list(dict.fromkeys(counter)),context_ids=list(dict.fromkeys(context)))

def _inside(app,f):
    return bool(app.package and (app.package==f.package or f.package.startswith(app.package+".")))

def audit(u,ss,ev):
    refs=[]
    direct=u.first(SINK)
    if direct:
        refs.append(ev.unit(u,"方法内有审计调用候选",direct))
    if u.lang=="java" and u.symbol!="<file>":
        if not u.facts & {"api","async","schedule","message","audit","account","configAction","auth"}:
            return assess(UNKNOWN,"内部处理方法需回查实际调用入口和上游统一操作审计，不能按方法计缺口。",context=refs)
        matches=[]
        for f in ss.aspects:
            refs.append(ev.point(f,f.first("@Aspect"),"发现切面类，单独不足以证明生效"))
            for advice in f.by_symbol.values():
                m=CUT.search(advice.text)
                if not m: continue
                annotation=m[1].split(".")[-1]
                if not re.search(r"audit|operationlog|oplog",annotation,re.I): continue
                tag=ss.annotations.get(annotation)
                point=ev.unit(advice,"精确方法注解切点",advice.first("@Around"))
                refs.append(point)
                binding=u.first(r"@(?:[\w.]+\.)?"+re.escape(annotation)+r"\b")
                if binding: refs.append(ev.unit(u,"入口注解文字对应",binding))
                app=next((a for a in ss.loaders if _inside(a,f) and _inside(a,u.file)
                          and "@SpringBootApplication" in a.text and "@EnableAspectJAutoProxy" in a.text),None)
                if not app or not tag: continue
                for src,expr,label in ((f,MANAGED,"切面容器注册"),(u.file,MANAGED,"入口容器注册"),
                                       (app,"@SpringBootApplication","包扫描入口"),
                                       (app,"@EnableAspectJAutoProxy","静态代理开关"),
                                       (tag,r"RetentionPolicy\.RUNTIME","注解运行期保留"),
                                       (f,SINK,"审计写入"),(f,r"\.proceed\s*\(","调用目标")):
                    line=src.first(expr)
                    if line: refs.append(ev.point(src,line,label))
                if any(not re.search(MANAGED,s.text) for s in (f,u.file)): continue
                if any(re.search(r"@(?:Profile|Conditional\w*|ComponentScan)|scanBasePackages|excludeFilters|\bfinal\s+class\b",s.text) for s in (f,u.file,app)): continue
                if not re.search(r"\bpublic\b",re.sub(r'"[^"]*"',"",u.text).split("{",1)[0]) or re.search(r"\b(?:private|static|final)\b",re.sub(r'"[^"]*"',"",u.text).split("{",1)[0]): continue
                if not re.search(r"RetentionPolicy\.RUNTIME",tag.text): continue
                if not (re.search(SINK,advice.text,re.I) and re.search(r"\.proceed\s*\(",advice.text)): continue
                if tag.package!=f.package and f"import {tag.package}.{annotation};" not in f.text and tag.package+"."+annotation!=m[1]: continue
                if binding and tag.package!=u.file.package and f"import {tag.package}.{annotation};" not in u.file.text and tag.package+"."+annotation not in u.text: continue
                matches.append((binding,point,list(refs)))
        positive=[v for v in matches if v[0]]
        if positive:
            binding,_,points=positive[0]
            if "async" in u.facts:
                return assess(PARTIAL,"已匹配入口切面，异步线程的主体传递与实际完成状态未证实。",points,[ev.unit(u,"异步边界",u.fact_line("async"))])
            return assess(OK,"入口注解与已声明的统一切面精确匹配，可见同包扫描、代理、运行期保留、放行和写入。仅确认静态绑定，运行与事务结果另核。",points)
        if matches:
            marker=ev.unit(u,"未命中当前已知切点的声明",u.fact_line("async") if "async" in u.facts else u.actual())
            detail="异步入口未沿用该方法注解路径，需核对主体传递与任务终态。" if "async" in u.facts else "入口未标注该方法注解，当前统一切点不能覆盖。"
            if direct: return assess(PARTIAL,detail+"方法内有独立写入候选，需核对等效性。",refs,[marker])
            return assess(FAIL,detail+"仅对该切点作结论，网关、其他审计服务和业务适用性待核。",(),[marker,matches[0][1]],refs)
    if direct: return assess(UNKNOWN,"方法内可见审计调用，尚未证明全路径与统一绑定。",refs)
    if u.lang=="python" and u.first(r"@audit"):
        refs.append(ev.unit(u,"Python 审计装饰器候选",u.first(r"@audit")))
    if "async" in u.facts:
        return assess(UNKNOWN,"异步入口待核对上下文传递、装饰器与任务结果。",context=refs)
    if refs: return assess(UNKNOWN,"存在公共审计候选，缺少可证明代理加载、匹配或实际审计写入的完整证据。",context=refs[:15])
    return assess(UNKNOWN,"未证明有效的统一绑定，核对网关、拦截器、事件及业务审计要求。")

def level(u,ss,ev):
    logs=[(i,m[1].upper()) for i,line in zip(u.numbers,u.lines) for m in LOG.finditer(line)]
    if not logs:
        return assess(UNKNOWN,"未定位可比较的直接日志事件，需核实统一处理和链路平台。")
    configs=[(f,n,l) for f,n,l in ss.thresholds if (u.lang=="python")==(f.lang=="python")]
    contexts=[ev.point(f,n,"默认日志阈值 "+l) for f,n,l in configs[:8]]
    if len(configs)!=1 or ss.overrides or re.search(r"(?:prod|profile|staging)",configs[0][0].path.split("/")[-1],re.I):
        contexts.extend(ev.point(f,n,"可能覆盖默认阈值") for f,n in ss.overrides[:5])
        return assess(UNKNOWN,"生产默认级别缺失、来源不唯一或存在覆盖，需补环境及包级配置。",
                      context=contexts+[ev.unit(u,"可见直接日志调用",logs[0][0])])
    f,n,threshold=configs[0]
    visible=[]
    hidden=[]
    for i,l in logs:
        use=visible if LEVELS[l]>=LEVELS[threshold] else hidden
        use.append(ev.unit(u,l+" 级事件",i))
    status=PARTIAL if visible and hidden else OK if visible else FAIL
    return assess(status,f"按唯一可见默认 {threshold} 阈值，直接日志 {len(visible)} 处可见、{len(hidden)} 处低于阈值。需确认应用绑定、环境覆盖和采集过滤。",
                  visible,hidden,contexts)

def diagnose(u,ss,ev):
    markers=[]
    extras=[]
    if "early" in u.facts: markers.append(("提前返回或中止",u.fact_line("early")))
    if "failure" in u.facts: markers.append(("异常传播或捕获",u.fact_line("failure")))
    if "async" in u.facts: markers.append(("异步未执行或执行失败",u.fact_line("async")))
    if "schedule" in u.facts: markers.append(("未调度、跳过与执行失败",u.fact_line("schedule")))
    if "external" in u.facts: markers.append(("外部超时或异常结果",u.fact_line("external")))
    if "write" in u.facts: markers.append(("写入失败或状态不一致",u.fact_line("write")))
    if "batch" in u.facts: markers.append(("批量部分失败",u.fact_line("batch")))
    evidence=[ev.unit(u,name,i) for name,i in markers]
    silent=u.first(r"(?:except(?:\s+\w+)?\s*:\s*pass\b|catch\s*\([^)]+\)\s*\{\s*\})")
    if silent: extras.append(ev.unit(u,"空处理分支",silent))
    result=dict(branches=[s for s,_ in markers] or ["入口终态"],
                branch_ids=evidence,weak=extras,position=f"{u.path}:{markers[0][1] if markers else u.actual()} {u.symbol}",
                event="关联业务终态与失败阶段，按批次统计成功和失败",
                fields=["脱敏对象标识","TraceId 或任务 ID","阶段","原因类别","耗时","尝试次数","最终结果"],
                level="成功或受控跳过 INFO，可恢复异常 WARN，最终失败 ERROR。已有等效事件时无需重复。",
                forbidden=["口令","令牌","连接串","原始报文","个人数据","未脱敏参数"])
    return result

def removed(old,new,ev):
    if not old: return assess()
    a=[ev.unit(old,"旧路径",old.actual())]
    if not new:
        return assess(UNKNOWN,"旧路径已删除或移动，跨文件替代及兼容性待核。",context=a)
    b=[ev.unit(new,"新路径",new.actual())]
    broad=r"catch\s*\(\s*(?:Throwable|Exception)\b|except\s+Exception\b"
    if old.first(broad) and not new.first(broad):
        return assess(UNKNOWN,"原宽泛异常处理不再可见，核对缩小捕获范围后的传播或统一处理器。",
                      counter=[ev.unit(old,"旧的捕获范围",old.first(broad))],context=b)
    lost=old.facts-new.facts
    if lost:
        return assess(UNKNOWN,"旧路径存在的约束或处理动作已不可见，需核对是否迁移。",counter=[ev.unit(old,"旧路径移除候选",old.fact_line(f)) for f in sorted(lost)],context=b)
    return assess(UNKNOWN,"原位置存在删除，需核对调用方、旧配置和替代路径。",context=a+b)

def evaluate(rule,u,ss,ev,ctx,links,extra,old_side=False):
    if not u: return assess(UNKNOWN,"当前位置不存在实现，需核对移除或替代路径。")
    check=rule["check"]
    if check=="audit": return audit(u,ss,ev)
    if check=="level": return level(u,ss,ev)
    if check=="retention":
        ids=[]
        if not old_side:
            for row in (ctx.get("retention") or {}).get("findings",[])[:15]:
                f=ss.get(row.get("path"))
                if f and row.get("line"):
                    ids.append(ev.point(f,row["line"],"复用专项留存候选"))
        note="复用本次日志老化线索，" if ids else ""
        return assess(UNKNOWN,note+"集中平台的路由匹配、保留和删除证明待补。应用滚动不证明远端留存。",context=ids)
    if check=="special":
        paths={u.path}
        if "resource" in u.facts: paths.update(v.path for v,reason in links if reason=="对照资源")
        rows=[r for p in sorted(paths) for r in extra.get((p,rule["id"]),[]) if r["path"]!=u.path or r["line"] in u.numbers]
        if old_side:
            rows=[v for v in rows if ev.records[v["evidence_ids"][0]]["side"]=="base"]
        else:
            rows=[v for v in rows if ev.records[v["evidence_ids"][0]]["side"]!="base"]
        if not rows: return assess(UNKNOWN,"触发条件已定位，尚需核对端到端契约和运行材料。")
        bad=[i for r in rows if r["status"]==FAIL for i in r["evidence_ids"]]
        refs=[i for r in rows if r["status"]!=FAIL for i in r["evidence_ids"]]
        notes=list(dict.fromkeys(r["observed_control"] for r in sorted(rows,key=lambda x:x["status"]!=FAIL)))
        return assess(FAIL if bad else UNKNOWN,"。".join(notes[:2]),counter=bad,context=refs)
    support=[]
    context=[]
    neg=[]
    if rule["indicator"]:
        for source in [u]+[v for v,reason in links if reason!="对照资源"]:
            hit=source.first(rule["indicator"])
            if hit:
                v=ev.unit(source,"本地或关联机制线索，需核对生效路径",hit)
                (support if source is u else context).append(v)
    fallback=FALLBACK.get(rule["id"])
    if fallback:
        for f in ss.common:
            if u.lang!=f.lang or f.path==u.path: continue
            i=f.first(fallback)
            if i: context.append(ev.point(f,i,"公共机制候选，未证明覆盖该入口"))
            if len(context)>=5: break
    note="可见局部机制，生效和分支完整性待核。" if support else "需补匹配链或外部材料，不能据此认定缺失。"
    if context: note+="存在关联或公共实现候选，未据此确认覆盖。"
    if check=="diagnose":
        detail=diagnose(u,ss,ev)
        context.extend(detail["branch_ids"])
        neg.extend(detail["weak"])
        note+="推演"+"、".join(detail["branches"])+"。"
    return assess(UNKNOWN,note,support,neg,context)
