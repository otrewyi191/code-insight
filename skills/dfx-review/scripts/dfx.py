"""Versioned, read-only DFx analysis. Invoked from the offline runner."""
import json
import re
from pathlib import Path
from collections import Counter, defaultdict
from dfx_index import Snapshot, LABELS, stable
from dfx_scene import make_scenes
from dfx_rules import load_rules,select,SPECIAL
from dfx_check import OK,PARTIAL,FAIL,NO,UNKNOWN,STATUSES,Evidence,evaluate,removed,diagnose

VERSION="2.0.0"
SEVERITY={"严重":0,"高":1,"中":2,"低":3}
KIND={"add":"新增","modify":"调整","delete":"删除","rename":"移动并调整","snapshot":"快照","format":"仅格式"}
RANK={FAIL:0,PARTIAL:1,UNKNOWN:2,OK:3,NO:4}

def _unique(items):
    return list(dict.fromkeys(items))

def _attr(base,new,old,previous,current):
    if not base: return "无法归因"
    if not new: return "旧路径移除，替代待核"
    if current in (NO,UNKNOWN): return "无法归因"
    if not old:
        return "本次新增缺口" if current in (FAIL,PARTIAL) else "本次新增覆盖"
    if previous==current:
        return "历史遗留" if current in (FAIL,PARTIAL) else "覆盖保持"
    if previous in (NO,UNKNOWN,None): return "无法归因"
    if current==OK: return "已补齐"
    if current==PARTIAL and previous==FAIL: return "既有问题改善"
    return "已有机制退化"

def _order(r):
    return (RANK[r["status"]],SEVERITY[r["risk"]],r["attribution"]!="已有机制退化",
            -len(r["change_ids"]),r["confidence"]!="高",r["path"],r["symbol"],r["rule_id"])

def _fact(u,facts):
    if not u: return ""
    words=[]
    if "schedule" in facts:
        words.append("按站点时间调度" if re.search(r"site[._]?(?:time|zone)",u.text,re.I) else "周期调度")
    if "async" in facts: words.append("异步处理")
    if "api" in facts: words.append("接口处理")
    if "external" in facts and "file" in facts and "sftp" in u.text.lower():
        words.append("通过 SFTP 获取第三方文件" if "third" in facts else "SFTP 文件传输")
    if "write" in facts: words.append("写入或更新状态")
    if "early" in facts: words.append("含中止分支")
    if "schema" in facts and re.search(r"not\s+null",u.text,re.I): words.append("表结构含非空约束")
    if "audit" in facts and not words: words.append("操作审计绑定")
    if "removed" in facts: words.append("原有逻辑或约束移除候选")
    if not words:
        words=[LABELS[k] for k in sorted(facts)[:5]]
    return "、".join(words)

def _summary(rows):
    counts=Counter(r["status"] for r in rows)
    evaluated=counts[FAIL]+counts[OK]+counts[PARTIAL]
    return dict(total=len(rows),applicable=len(rows)-counts[NO],evaluated=evaluated,
                unknown=counts[UNKNOWN],unfinished=counts[UNKNOWN],
                by_status={k:counts[k] for k in STATUSES},
                by_attribution=dict(Counter(r["attribution"] for r in rows)),
                by_dimension=dict(Counter(r["dimension"] for r in rows)),
                flagged=counts[FAIL]+counts[PARTIAL])

def _extra(ctx,active,focus,rules):
    dims=active & SPECIAL
    if not dims or not focus: return {},{}
    import special
    ext=special.analyze(dict(ctx,changes=focus),sorted(dims))
    bykey=defaultdict(list)
    ext["findings"]=[row for row in ext.get("findings",[]) if row["rule_id"] in rules]
    for row in ext["findings"]: bykey[(row["path"],row["rule_id"])].append(row)
    return ext,bykey

def _triggered(pairs,rules):
    result={}
    for k,s in pairs.items():
        candidates=[]
        u=s["new"] or s["old"]
        for rule in rules.values():
            if u.lang not in rule["languages"]: continue
            triggers=s["facts"].intersection(rule["trigger"])
            if not triggers: continue
            if s["reasons"]=={"公共策略反查"}:
                if rule["dimension"] not in ("audit","security","diagnosis","evolution","reliability"): continue
            candidates.append((rule,sorted(triggers)))
        if candidates: result[k]=candidates
    return result

def _scene(obj,ctx,changes,ev):
    u=obj["new"] or obj["old"]
    paths=[]
    facts=defaultdict(list)
    sid=stable(ctx["repo"]+"-S",u.path,u.symbol)
    change_ids=sorted(obj["ids"])
    refs=[]
    primary=[]
    for v,reason,side in [(obj["new"],"当前路径","target"),(obj["old"],"开发基线","base")]+[
         (w,reason,"linked") for w,reason in obj["links"]]:
        if not v: continue
        eid=ev.unit(v,reason)
        refs.append(eid)
        paths.append(dict(path=v.path,line=v.actual(),symbol=v.symbol,relation=reason,evidence_id=eid))
        if side=="linked" and reason!="同语言直接调用候选": continue
        for fact in sorted(v.facts):
            if fact in obj["facts"]: facts[fact].append(ev.unit(v,LABELS[fact],v.fact_line(fact)))
    for c in (changes[cid] for cid in change_ids):
        for key,seq,v in (("path","added",obj["new"]),("old_path","removed",obj["old"])):
            if not v or (c.get(key) or c["path"])!=v.path: continue
            if c["id"] not in primary: primary.append(c["id"])
            changed=set(c[seq])
            marker=next((i for i in v.numbers if i in changed and v.file.lines[i-1].strip()),None)
            if marker:
                point=ev.unit(v,"旧变更行" if seq=="removed" else "当前变更行",marker)
                refs.insert(0,point)
                if seq=="removed" and "removed" in obj["facts"]: facts["removed"].append(point)
    p=changes[(primary or change_ids)[0]]
    kind=KIND.get(p["kind"],"调整") if primary else "存量回查"
    return dict(scenario_id=sid,change_ids=change_ids,change_fact=kind+" · "+_fact(u,obj["facts"]),
                path=u.path,line=u.actual(),symbol=u.symbol,language=u.lang,
                facts=[dict(fact=f,label=LABELS[f],evidence_ids=_unique(facts.get(f) or refs)) for f in sorted(obj["facts"])],
                evidence_ids=_unique(refs),relations=paths,scope_reasons=sorted(obj["reasons"]))

def _one(rule,trigger,obj,s,ctx,old_ss,new_ss,ev,supp):
    u=obj["new"] or obj["old"]
    old,new=obj["old"],obj["new"]
    pre=evaluate(rule,old,old_ss,ev,ctx,old_ss_links(old_ss,old),supp,True) if old else None
    now=evaluate(rule,new,new_ss,ev,ctx,obj["links"],supp)
    excluded=sorted(set(rule["exclude"]) & obj["facts"])
    if excluded:
        from dfx_check import assess
        now=assess(NO,"命中排除条件 "+"、".join(LABELS[f] for f in excluded))
    elif rule["check"]=="removed":
        now=removed(old,new,ev)
    elif rule["check"]=="validate" and old and new and "validation" in old.facts-new.facts:
        now["counter_ids"].append(ev.unit(old,"旧入口显式校验已不可见",old.fact_line("validation")))
        now["observed_control"]="旧路径原有显式校验在当前位置已不可见，需核对替代校验、组绑定与公共机制。"
    indirect=[]
    for f in s["facts"]:
        if f["fact"] in trigger: indirect.extend(f["evidence_ids"])
    previous=pre["status"] if pre else None
    status=now["status"]
    attribution=_attr(ctx.get("base"),new,old,previous,status)
    prev_ids=[] if not pre else _unique(pre["support_ids"]+pre["counter_ids"]+pre["context_ids"])
    refs=_unique(s["evidence_ids"]+indirect+now["support_ids"]+now["counter_ids"]+now["context_ids"]+prev_ids)
    severity=rule["severity"]
    priority=("P"+str(SEVERITY[severity]) if status in (FAIL,PARTIAL) else "待定" if status==UNKNOWN else "无需整改")
    review=("业务决策待定" if rule["id"]=="DFX-AUD-002" and "query" in obj["facts"] else
            "需要环境验证" if status==UNKNOWN and rule["dimension"] in ("upgrade","retention","operations") else
            "静态子项已核对" if status in (OK,FAIL,PARTIAL) else "规则排除" if status==NO else "候选")
    confidence="高" if status!=UNKNOWN and rule["check"] in ("audit","special") else "中" if status!=UNKNOWN else "低"
    cid=stable(ctx["repo"]+"-D",s["scenario_id"],rule["id"])
    result=dict(now,id=cid,scenario_id=s["scenario_id"],change_ids=s["change_ids"],change_fact=s["change_fact"],
        path=u.path,line=u.actual(),symbol=u.symbol,rule_id=rule["id"],rule_version=rule["version"],dimension=rule["dimension"],
        name=rule["name"],mode=rule["mode"],trigger_facts=trigger,trigger_reason="、".join(LABELS[t] for t in trigger),
        expected_control=rule["description"],attribution=attribution,confidence=confidence,review_state=review,
        evidence_grade="静态直接" if status in (OK,FAIL,PARTIAL) else "静态线索",evidence_ids=refs,
        risk=severity,priority=priority,impact=rule["impact"],recommendation=rule["recommendation"],
        next_check=rule["method"],acceptance=rule["acceptance"],baseline_status=previous,baseline_evidence_ids=prev_ids,
        baseline_observation=pre["observed_control"] if pre else None,
        exposure="新增路径" if new and not old and ctx.get("base") else "存量路径" if old else "快照",
        root_version="基线已有" if attribution=="历史遗留" else "需另查公共根因来源")
    if not old and new and ctx.get("base") and rule["check"]=="level" and status in (FAIL,PARTIAL):
        for proof in now["context_ids"]:
            e=ev.records[proof]
            corresponding=old_ss.get(e["path"])
            if corresponding and len(old_ss.thresholds)==1 and len(new_ss.thresholds)==1 and not old_ss.overrides:
                f,i,prior_level=old_ss.thresholds[0]
                if f.path==e["path"] and prior_level==new_ss.thresholds[0][2]:
                    baseline=ev.point(f,i,"原有默认日志级别 "+prior_level)
                    result["root_version"]="沿用基线默认级别，新增事件在该阈值下不可见"
                    result["baseline_evidence_ids"].append(baseline)
                    result["evidence_ids"].append(baseline)
    if rule["check"]=="diagnose" and new:
        result["diagnostic"]=diagnose(new,new_ss,ev)
    return result

def old_ss_links(ss,u):
    return [(child,"同语言直接调用候选") for child in ss.children(u)] if u else []

def issues(rows,repo):
    # Merge only identical proof for a shared control. Never discard path-level differences.
    grouped={}
    for r in rows:
        if r["status"] not in (FAIL,PARTIAL): continue
        refs=r["context_ids"] if r["rule_id"]=="DFX-LOG-001" else []
        key=(r["rule_id"],tuple(refs) or r["scenario_id"],r["attribution"])
        issue=grouped.setdefault(key,dict(id=stable(repo+"-F",*key),rule_id=r["rule_id"],
            name=r["name"],risk=r["risk"],priority=r["priority"],attribution=r["attribution"],
            impact=r["impact"],recommendation=r["recommendation"],acceptance=r["acceptance"],
            status="静态子项待业务复核",scenarios=[],evidence_ids=[],change_ids=[]))
        issue["scenarios"].append(dict(scenario_id=r["scenario_id"],check_id=r["id"],trigger=r["trigger_reason"],
                                  status=r["status"],path=r["path"],symbol=r["symbol"]))
        issue["evidence_ids"]=_unique(issue["evidence_ids"]+r["evidence_ids"])
        issue["change_ids"]=_unique(issue["change_ids"]+r["change_ids"])
        r["issue_id"]=issue["id"]
    return list(grouped.values())

def analyze(ctx,dimensions=None,rules_dir=None):
    ctx=ctx.copy()
    dims=select(dimensions)
    rules,source,disabled,digest=load_rules(rules_dir)
    rules={k:v for k,v in rules.items() if v["dimension"] in dims}
    # Working and index versions must remain distinguishable from HEAD.
    if ctx.get("source") in ("WORKTREE","INDEX"):
        ctx["target"]=ctx["source"]+"@"+ctx.get("snapshot","")[:12]
    ctx["target"]=ctx.get("target") or "SNAPSHOT"
    old_ss=Snapshot(ctx["before"],ctx.get("base"),dims)
    new_ss=Snapshot(ctx["after"],ctx["target"],dims)
    pairs,changes,skipped,focus=make_scenes(ctx,old_ss,new_ss)
    selected=_triggered(pairs,rules)
    active={rule["dimension"] for ruleset in selected.values() for rule,_ in ruleset}
    ev=Evidence(ctx)
    ext,supp=_extra(ctx,active,focus,rules)
    for e in ext.pop("evidence",[]): ev.records[e["id"]]=e
    cases=[]
    rows=[]
    for key,triggered in selected.items():
        obj=pairs[key]
        s=_scene(obj,ctx,changes,ev)
        cases.append(s)
        for rule,triggers in triggered:
            r=_one(rule,triggers,obj,s,ctx,old_ss,new_ss,ev,supp)
            rows.append(r)
    rows.sort(key=_order)
    alerts=issues(rows,ctx["repo"])
    excluded={c["change_id"] for c in skipped}
    evaluated={i for c in cases for i in c["change_ids"]}
    for i,c in changes.items():
        if i not in excluded|evaluated:
            skipped.append(dict(change_id=i,path=c["path"],reason="当前维度无适用规则"))
    degraded=[dict(path=f.path,version=f.version,reason=f.degraded) for ss in (old_ss,new_ss)
              for f in ss.opened.values() if f.degraded]
    data=dict(schema_version=VERSION,run_id=ctx["run_id"],repo=ctx["repo"],target=ctx["target"],base=ctx.get("base"),
              release=ctx.get("release"),dimensions=sorted(dims),evaluated_dimensions=sorted(active),
              rule_hash=digest,disabled_rules=disabled,
              rules={k:dict(version=v["version"],name=v["name"],source=source[k],dimension=v["dimension"],mode=v["mode"]) for k,v in rules.items()},
              changes=[{k:c[k] for k in ("id","path","kind","old_path") if k in c} for c in ctx["changes"]],
              summary=_summary(rows),scenarios=cases,checks=rows,evidence=ev.records,issues=alerts,
              exclusions=skipped,degraded=degraded,special=ext,
              scope_notes=ctx.get("notes",[]),review_basis="内置参考与已加载的企业增量，仅核对可见静态证据")
    data["summary"]["issues"]=len(alerts)
    return data

def validate(data):
    cases={s["scenario_id"] for s in data["scenarios"]}
    refs=set(data["evidence"])
    changes={c["id"] for c in data["changes"]}
    seen=set()
    for row in data["checks"]:
        key=(row["scenario_id"],row["rule_id"])
        if (key in seen or key[0] not in cases or key[1] not in data["rules"] or row["status"] not in STATUSES
            or not row["evidence_ids"] or set(row["evidence_ids"])-refs or set(row["change_ids"])-changes
            or not row["expected_control"] or not row["trigger_reason"] or not row["acceptance"]):
            raise ValueError("DFx 判定重复、证据或契约无效")
        seen.add(key)
    for group in (data["scenarios"],data["issues"],data["special"].get("findings",[]),data["special"].get("upgrade_matrix",[])):
        for item in group:
            if set(item.get("evidence_ids",[]))-refs or set(item.get("change_ids",[]))-changes:
                raise ValueError("DFx 专项或问题清单引用无效")
    if data["summary"]["total"]!=len(seen): raise ValueError("DFx 统计不一致")
    return True

def review(ctx,out,dimensions=None,rules_dir=None):
    data=analyze(ctx,dimensions,rules_dir)
    validate(data)
    from dfx_report import markdown
    md=markdown(data)
    out=Path(out)
    out.mkdir(parents=True,exist_ok=True)
    for path,text in [(out/"dfx.json",json.dumps(data,ensure_ascii=False,indent=2)+"\n"),(out/"dfx.md",md)]:
        with path.open("x",encoding="utf-8") as f: f.write(text)
    return data
