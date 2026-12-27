"""Bounded Markdown tables. Full lists remain available as JSON."""
import html
from collections import Counter


def escape(x):
    return html.escape(str(x),quote=False).replace("|","&#124;").replace("\n"," ").replace("\r"," ").replace("[","&#91;").replace("`","&#96;")

def table(head,rows,limit=100):
    lines=["","| "+" | ".join(head)+" |","|"+"---|"*len(head)]
    for i,r in enumerate(rows):
        if i>=limit:
            lines.extend(["",f"此表节选前 {limit} 行，完整记录见 JSON。"])
            break
        lines.append("| "+" | ".join(escape(x) for x in r)+" |")
    return lines+[""]

def counts(d):
    return "、".join(str(k)+" "+str(v) for k,v in d.items() if v) or "无"

def where(r):
    return f"{r['path']}:{r['line']} "+(r["symbol"] if r.get("symbol")!="<file>" else "")

def sample(r):
    return " ".join(list(dict.fromkeys(r["counter_ids"]+r["support_ids"]+r["context_ids"]+r["evidence_ids"]))[:2])

def markdown(data):
    rows=data["checks"]
    s=data["summary"]
    lines=["# DFx 变更评审" if data["base"] else "# DFx 快照评审","",
           f"仓库 {escape(data['repo'])} · 开发基线 {escape(data.get('base') or '未提供')} · 目标 {escape(data['target'])}",
           "",f"共 {s['total']} 个场景与规则组合。适用候选 {s['applicable']}，静态子项有判定 {s['evaluated']}，待确认 {s['unknown']}，合并后问题线索 {s['issues']} 项。",
           "","规则为参考基线。命中只表示要检查，静态子项的判定不代表运行时或整项合规。未知项未计作通过。",
           "","[完整判定与证据索引](dfx.json)",""]
    if rows:
        lines+=["## 评审摘要","",
                "1. **行为与影响**　"+"。".join(escape(c["symbol"] if c["symbol"]!="<file>" else c["path"])+" "+escape(c["change_fact"])
                  for c in sorted(data["scenarios"],key=lambda c:c["symbol"]=="<file>")[:6]),
                "2. **触发原因**　"+"、".join(dict.fromkeys(f["label"] for c in data["scenarios"] for f in c["facts"]))+"。各维度组合数为 "+counts(s["by_dimension"])+"。",
                "3. **现有机制**　"+("。".join(escape(r["symbol"])+" "+r["observed_control"] for r in rows if r["status"]=="已满足")[:350] or "尚未核实完整绑定，局部候选与反证见下表。"),
                "4. **变化归因**　"+counts(s["by_attribution"])+"。",
                "5. **优先处理**　"+("。".join(escape(v["name"])+" "+escape(v["recommendation"]) for v in data["issues"][:3]) or "先核实依据不足的关键路径，勿直接将候选转为缺陷。"),""]
        if data["issues"]:
            lines+=["## 静态子项待业务复核"]
            lines+=table(("问题编号","影响场景","子项及归因","风险","优先级","影响","最小建议","验收"),
                ((v["id"],"、".join(c["symbol"] if c["symbol"]!="<file>" else c["path"] for c in v["scenarios"][:6]),
                v["name"]+" · "+v["attribution"],v["risk"],v["priority"],v["impact"],v["recommendation"],v["acceptance"]) for v in data["issues"]))
        for dim,title in [("audit","操作审计覆盖矩阵"),("diagnosis","默认日志与定位矩阵")]:
            group=[r for r in rows if r["dimension"]==dim]
            if not group: continue
            lines+=["## "+title]
            lines+=table(("业务位置","核对要求","现有机制与缺口","判定","证据节选"),
                ((where(r),r["name"],r["observed_control"],r["status"],sample(r)) for r in group),40)
            if dim=="diagnosis":
                lines+=["日志字段限脱敏对象标识、关联 ID、阶段、原因分类、耗时、尝试次数和终态。禁止记录凭据、原始报文、个人数据和未脱敏参数。",""]
                details=[r["diagnostic"] for r in group if "diagnostic" in r]
                if details:
                    lines+=table(("建议位置","核对分支","事件","级别与限制"),((d["position"],"、".join(d["branches"]),d["event"],d["level"]) for d in details),25)
        if data["special"]:
            import special
            lines += [special.markdown(data["special"])]
        unknown=[r for r in rows if r["status"]=="证据不足，待确认"]
        if unknown:
            lines+=["## 仍需哪些材料",""]
            for rule,group in list({r["rule_id"]:r for r in unknown}.items())[:12]:
                lines+=["- "+escape(rule)+" "+escape(group["next_check"])]
            lines+=[""]
        lines+=["## 变更追踪表","","每行对应一个场景和一条规则。未满足仅限表中具体子条件，优先复核本次退化。"]
        lines+=table(("变更位置","业务动作","触发项与理由","已有机制","证据节选","判定","归因","建议"),
           ((where(r),r["change_fact"],r["rule_id"]+" "+r["name"]+" · "+r["trigger_reason"],r["observed_control"],sample(r),r["status"],r["attribution"],
            r["recommendation"] if r["status"] in ("未满足","部分满足") else "保留现有绑定" if r["status"]=="已满足" else r["next_check"]) for r in rows),120)
        if data["evidence"]:
            lines+=["## 证据位置"]
            lines+=table(("证据编号","位置","配置键","版本","静态观察"),
                ((eid,where(e),e.get("config_key",""),e.get("version",""),"、".join(e.get("observations",[])) or "专项补证") for eid,e in data["evidence"].items()),120)
    else:
        lines+=["当前范围没有触发所选规则。此结果只说明未发现可分析的适用变更。",""]
    lines+=["## 范围与局限","",
           "Python 以 AST 定位，Java 使用词法方法范围。只沿唯一可辨的同语言直接调用与显式键引用补证。动态代理、跨语言协议、运行开关和外部平台需按证据单独核实。",
           "",f"规则集摘要 {data['rule_hash'][:16]}，生效维度 {'、'.join(data['dimensions'])}。规则版本、计数与原始证据索引见 JSON。",""]
    lines+=["- "+escape(t) for t in data["scope_notes"]]
    for group,label in [("exclusions","排除项"),("degraded","解析降级")]:
        if data[group]:
            lines+=["","### "+label]
            lines+=table(("位置","原因"),((r["path"],r["reason"]) for r in data[group]),30)
    return "\n".join(lines).strip()+"\n"
