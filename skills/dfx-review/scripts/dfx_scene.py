"""Resolve changed locations to scenes. Reuse controls only through explicit evidence."""
import ast
import re
from collections import defaultdict

from dfx_index import ENTRY,TEST,labels,language

def same(a,b):
    if not a or not b: return False
    if a.lang=="python":
        try: return ast.dump(ast.parse(a.text))==ast.dump(ast.parse(b.text))
        except (SyntaxError,ValueError,RecursionError,OverflowError): return False
    # Do not erase whitespace inside strings or config values.
    if a.lang in ("java","web"):
        token=r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\w+|[^\s]'''
        return re.findall(token,a.text)==re.findall(token,b.text)
    return [x for x in a.lines if x.strip()]==[x for x in b.lines if x.strip()]

def location(src,key):
    return src.by_symbol.get(key) if src else None

def cid(c):
    return c["id"]

def all_keys(src,lines):
    return {src.owner.get(i,"<file>") for i in lines if 1<=i<=len(src.lines) and src.lines[i-1].strip()} if src else set()

def _effective(c,a,b):
    """Ignore incidental Java whitespace in a diff that also changes behaviour."""
    keep={k:set(c[k]) for k in ("added","removed")}
    if not (a and b and a.lang=="java" and keep["added"] and keep["removed"]): return keep
    token=r'''"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\w+|\+\+|--|==|!=|[^\s]'''
    def normalized(source,indices):
        slots=defaultdict(list)
        for n in sorted(indices):
            if 0<n<=len(source.lines):
                sig=tuple(re.findall(token,source.lines[n-1]))
                slots[sig].append(n)
        return slots
    rows=normalized(a,keep["removed"])
    adds=normalized(b,keep["added"])
    for sig in rows.keys() & adds.keys():
        count=min(len(rows[sig]),len(adds[sig]))
        keep["added"].difference_update(adds[sig][:count])
        keep["removed"].difference_update(rows[sig][:count])
    return keep

def make_scenes(ctx,before,after):
    changed_numbers={}
    source_changes=ctx["changes"]
    changes={}
    pairs={}
    skipped=[]
    focus=[]
    shared=[]
    def include(c,key,old,new,reason="直接变更"):
        u=new or old
        if not u: return
        k=(u.path,key)
        obj=pairs.setdefault(k,dict(old=old,new=new,ids=set(),reasons=set(),links=[],facts=set(),direct=set()))
        obj["ids"].add(cid(c))
        obj["reasons"].add(reason)
        for v in (old,new):
            if v: obj["facts"].update(v.facts)
        if reason=="直接变更":
            for side,src in (("added",new),("removed",old)):
                if not src: continue
                keep=changed_numbers[cid(c)][side]
                changed=[src.file.lines[i-1] for i in src.numbers if i in keep]
                if changed:
                    obj["direct"].update(labels(src.path,src.lang,changed))
                    if any(re.search(r"\b(?:return|break|continue)\b",l) for l in changed) and "early" in src.facts:
                        obj["direct"].add("early")
        if old and reason=="直接变更" and c["kind"]!="snapshot" and (
            not new or old.facts-new.facts or (c.get("removed") and not c.get("added"))
            or (re.search(r"catch\s*\(\s*(?:Throwable|Exception)\b|except\s+Exception\b",old.text)
                and not re.search(r"catch\s*\(\s*(?:Throwable|Exception)\b|except\s+Exception\b",new.text))
            or (old.lang=="config" and new and
                {old.file.key(i) for i in old.numbers}-{new.file.key(i) for i in new.numbers}-{""})):
            obj["facts"].add("removed")
            obj["direct"].add("removed")
        if c["kind"]!="snapshot" and ("shared" in obj["facts"] or "logconfig" in obj["direct"] or (u.lang=="java" and "@Aspect" in u.file.text)):
            if reason=="直接变更": shared.append((c,old,new))
        if reason=="直接变更" and old and new:
            if u.lang in ("sql","config","web"):
                obj["facts"].intersection_update(obj["direct"])
            elif obj["direct"] - {"removed"} and obj["direct"] <= {"audit","log","logconfig","auth","validation","removed"}:
                # A changed annotation alone cannot turn an existing transfer into a new transfer.
                obj["facts"].intersection_update(obj["direct"])
            elif "shared" in obj["facts"] and u.lang in ("java","python"):
                obj["direct"].add("shared")
    for c in source_changes:
        p=c["path"]
        prev=c.get("old_path") or p
        k=c["kind"]
        reason=c.get("excluded")
        if TEST.search(p): reason="测试、生成或三方文件"
        elif k=="format": reason="注释或格式变更"
        elif k=="rename" and not (c.get("added") or c.get("removed")): reason="纯移动或重命名，按路径核查构建引用"
        elif language(p)=="other" and not p.endswith((".proto",".graphql",".thrift",".sh",".xml",".gradle",".jsp",".avsc",".sql",".gql",".po",".resx",".service",".tf",".tfvars",".hcl",".ftl")): reason="非当前支持的业务材料"
        if not reason:
            old=before.get(prev) if k not in ("add","snapshot") else None
            new=after.get(p) if k!="delete" else None
            if not (old or new): reason="未取得文件材料"
            elif same(old,new): reason="注释、格式或纯移动，规范化后业务内容不变"
        if reason:
            skipped.append(dict(change_id=cid(c),path=p,reason=reason))
            continue
        changed_numbers[cid(c)]=_effective(c,old,new)
        changes[cid(c)]=c
        focus.append(c)
        effective=changed_numbers[cid(c)]
        selected=all_keys(old,effective["removed"])|all_keys(new,effective["added"])
        if not selected and k in ("add","delete","snapshot"):
            selected=set((new or old).by_symbol)
        if not selected:
            skipped.append(dict(change_id=cid(c),path=p,reason="未取得业务变更行"))
        seen=False
        for key in sorted(selected):
            a,b=location(old,key),location(new,key)
            if not a and not b: continue
            if not (a and a.facts or b and b.facts) and k in ("add","snapshot"):
                continue
            seen=True
            include(c,key,a,b)
        if selected and not seen:
            skipped.append(dict(change_id=cid(c),path=p,reason="无匹配的业务动作或配置线索"))
    if shared:
        # Only re-open unchanged business entry files for a changed shared policy.
        for p,text in after.files.items():
            if TEST.search(p) or not p.endswith((".java",".py")): continue
            if not re.search(r"@|\.debug\(|\.error\(|\.info\(|\.warn\(",text): continue
            src=after.get(p)
            for u in src.by_symbol.values():
                if u.symbol=="<file>" or not location(before.get(p),u.symbol): continue
                for c,old,new in shared:
                    shared_unit=new or old
                    if shared_unit.path==p: continue
                    if "logconfig" in shared_unit.facts:
                        matched="log" in u.facts
                    else:
                        matched=(u.lang==shared_unit.lang and bool(u.facts & ENTRY))
                    if matched:
                        include(c,u.symbol,location(before.get(p),u.symbol),u,"公共策略反查")
                        related=pairs[(u.path,u.symbol)]
                        related["links"].append((shared_unit,"策略变更点"))
                        if related["reasons"]=={"公共策略反查"} and "logconfig" in shared_unit.facts:
                            related["facts"].intersection_update({"log"})
                        elif related["reasons"]=={"公共策略反查"} and "@Aspect" in shared_unit.file.text:
                            related["facts"]={"audit"}
    # Resolve typed call edges and key bindings. Match the resource pair as one scene.
    owners=defaultdict(list)
    paired={}
    for key,obj in list(pairs.items()):
        u=obj["new"] or obj["old"]
        if "resource" in obj["facts"]:
            group=re.sub(r"(?i)(?:^|[_\.-])(?:en|zh)(?:[_-](?:cn|us|gb))?(?=\.)","_",u.path)
            if group in paired:
                dest=paired[group]
                pairs[dest]["links"].append((u,"对照资源"))
                pairs[dest]["ids"].update(obj["ids"])
                del pairs[key]
            else: paired[group]=key
    # Reverse map literal configuration and resource names, avoiding an all-pairs scan.
    mapping=defaultdict(list)
    for k,obj in pairs.items():
        v=obj["new"] or obj["old"]
        if v.lang=="config":
            for i in v.numbers:
                name=v.file.key(i)
                if name: mapping[name].append((k,i))
        if v.lang=="sql":
            for table in re.findall(r"\b(?:table|into|update)\s+(\w+)",v.text,re.I):
                mapping["table:"+table.lower()].append((k,v.actual()))
    for key,obj in pairs.items():
        u=obj["new"] or obj["old"]
        if u.lang not in ("java","python") or not obj["facts"] & ENTRY: continue
        children=(after if obj["new"] else before).children(u)
        for child in children:
            if child.facts & ENTRY: continue
            obj["links"].append((child,"同语言直接调用候选"))
            obj["facts"].update(child.facts)
            match=(child.path,child.symbol)
            if match in pairs:
                obj["ids"].update(pairs[match]["ids"])
                owners[match].append(key)
        names=re.findall(r"""(?<=["'{])([a-zA-Z_][\w.-]{0,95})(?=["'}])""",u.text)
        names.extend("table:"+t.lower() for t in re.findall(r"\b(?:into|from|table|update)\s+(\w+)\b",u.text,re.I))
        grouped={}
        for name in names:
            for k,line in mapping.get(name,[]): grouped.setdefault(k,line)
        for k,line in grouped.items():
            v=pairs[k]
            target=v["new"] or v["old"]
            if target:
                obj["links"].append((target,"显式键或表名对应"))
                obj["ids"].update(v["ids"])
                # Data concerns are evaluated once under their own artifact.
                for linked,reason in v["links"]: obj["links"].append((linked,reason))
    for child in owners: pairs.pop(child,None)
    return pairs,changes,skipped,focus
