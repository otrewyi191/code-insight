"""Validated built-in and company JSON rules."""
import hashlib
import json
import re
from pathlib import Path
from dfx_index import LABELS

BUILTINS=Path(__file__).resolve().parent.parent/"rules"
DIMS={"security","audit","diagnosis","retention","upgrade","globalization","ipv6","reliability","performance","evolution","operations"}
SPECIAL={"upgrade","globalization","ipv6"}
FIELDS=set("id version name description dimension languages trigger exclude applies_to exclusions evidence method criteria positive negative severity impact recommendation acceptance indicator check mode".split())
MODES={"自动子项","候选提取","语义复核"}
CHECKS={"signal","audit","diagnose","level","validate","removed","retention","special"}
LANG={"java","python","config","sql","web","other"}

def _pairs(pairs):
    d={}
    for k,v in pairs:
        if k in d: raise ValueError("规则 JSON 有重复字段")
        d[k]=v
    return d

def _read(directory):
    directory=Path(directory)
    if directory.is_symlink(): raise ValueError("规则目录不允许符号链接")
    paths=sorted(directory.glob("*.json")) if directory.is_dir() else [directory]
    if not paths: raise ValueError("规则目录缺少 JSON")
    for p in paths:
        if p.is_symlink() or not p.is_file() or p.stat().st_size>2*1024*1024:
            raise ValueError("规则文件不存在、过大或为符号链接")
        data=json.loads(p.read_text(encoding="utf-8-sig"),object_pairs_hook=_pairs)
        if not isinstance(data,list) or not all(isinstance(row,dict) for row in data):
            raise ValueError("规则文件必须为对象数组")
        yield from data

def _validate(row):
    labels={"languages":LANG,"trigger":set(LABELS),"exclude":set(LABELS)}
    if set(row)!=FIELDS: raise ValueError("规则字段缺失或不支持")
    for k,v in row.items():
        if k in labels:
            if (not isinstance(v,list) or (k!="exclude" and not v) or
                any(not isinstance(i,str) or i not in labels[k] for i in v)
                or len(set(v))!=len(v)): raise ValueError("规则匹配条件非法")
        elif not isinstance(v,str) or (k!="indicator" and not v.strip()) or len(v)>1000:
            raise ValueError("规则字段类型、长度或取值非法")
    if (not re.fullmatch(r"[A-Z][A-Z0-9-]{2,55}",row["id"]) or
        not re.fullmatch(r"\d+\.\d+\.\d+",row["version"]) or
        row["dimension"] not in DIMS or row["mode"] not in MODES or row["check"] not in CHECKS or
        row["severity"] not in ("高","中","低","严重") or set(row["trigger"]) & set(row["exclude"]) or
        (row["check"]=="signal" and row["mode"]=="自动子项")):
        raise ValueError("规则编号、版本、维度、检测器、等级或触发条件冲突")
    try: re.compile(row["indicator"],re.I)
    except (re.error,OverflowError) as e: raise ValueError("规则信号表达式非法") from e

def load_rules(rules_dir=None):
    entries={}
    source={}
    for row in _read(BUILTINS):
        _validate(row)
        if row["id"] in entries: raise ValueError("内置规则编号重复")
        entries[row["id"]]=row
        source[row["id"]]="内置参考"
    disabled=[]
    edits=set()
    if rules_dir:
        for patch in _read(rules_dir):
            k=patch.get("id")
            if not isinstance(k,str) or k in edits:
                raise ValueError("企业规则编号缺失、重复或操作冲突")
            edits.add(k)
            action=patch.pop("action","add")
            if action=="disable":
                if k not in entries or set(patch)!={"id"}: raise ValueError("禁用规则不存在或字段冲突")
                del entries[k]
                disabled.append(k)
                continue
            if action=="override":
                if k not in entries or patch.get("version",entries[k]["version"])==entries[k]["version"]:
                    raise ValueError("覆盖必须指定已有规则和新版本")
                if any(f in patch and patch[f]!=entries[k][f] for f in ("check","dimension","mode")):
                    raise ValueError("不能用覆盖切换检测器、维度或自动化级别")
                entry={**entries[k],**patch}
            elif action=="add":
                if k in entries or patch.get("check")!="signal": raise ValueError("新增规则编号冲突或检测器不允许")
                entry=patch
            else:
                raise ValueError("不支持的规则操作")
            _validate(entry)
            entries[k]=entry
            source[k]="企业"+("覆盖" if action=="override" else "新增")
    digest=hashlib.sha256(json.dumps([entries,disabled],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    return entries,source,disabled,digest

def select(dimensions):
    if not dimensions: return DIMS.copy()
    if isinstance(dimensions,str): dimensions=dimensions.split(",")
    selected=set(dimensions)
    if selected-DIMS: raise ValueError("DFx 维度不存在")
    return selected
