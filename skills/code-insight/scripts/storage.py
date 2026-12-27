"""Collect DDL, mapper statements and deployment declarations, without executing them."""
import re
from bisect import bisect_left
import xml.etree.ElementTree as ET
from pathlib import PurePosixPath

ID = r'(?:[`"\[]?[\w$]+[`"\]]?)'
QID = ID + r'(?:\.' + ID + r')?'

def clean(s):
    return re.sub(r'[^.\w$-]', '', s or '')[:140]

def parts(body):
    start = level = 0
    for i, c in enumerate(body):
        if c == '(':
            level += 1
        elif c == ')':
            if level == 0:
                yield start, body[start:i]
                return
            level -= 1
        elif c == ',' and not level:
            yield start, body[start:i]
            start = i+1
    if start < len(body):
        yield start, body[start:]

def sql(text):
    # Blank comments and literal contents, preserving offsets and line numbers.
    text = re.sub(r"/\*[\s\S]*?\*/|--[^\n]*|'(?:''|[^'])*'", lambda m:re.sub(r'[^\n]', ' ', m[0]), text)
    out=[]
    ends=[m.start() for m in re.finditer(r"\n",text)]
    def emit(kind, name, owner, detail, pos, **extra):
        out.append(dict(kind=kind,name=name,owner=owner,detail=detail,line=bisect_left(ends,pos)+1,**extra))
    for m in re.finditer(r'\bCREATE\s+(?:TEMP(?:ORARY)?\s+)?TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?('+QID+r')\s*\(',text,re.I):
        tab=clean(m[1])
        emit('table',tab,'DDL','建表声明',m.start())
        stop=text.find(';',m.end())
        segment=text[m.end():stop if stop>=0 else len(text)]
        for offset,raw in parts(segment):
            pos=m.end()+offset+len(raw)-len(raw.lstrip())
            seg=' '.join(raw.strip().split())
            seg=re.sub(r'^CONSTRAINT\s+'+ID+r'\s+','',seg,flags=re.I)
            colmatch=re.match(r'('+ID+r')\s+([A-Za-z][\w.]*(?:\s*\(\s*\d+(?:\s*,\s*\d+)?\s*\))?(?:\s+(?:varying|precision|unsigned))?)',seg,re.I)
            fk=re.search(r'\bREFERENCES\s+('+QID+r')\s*\(([^()]+)\)',seg,re.I)
            con=re.match(r'^(?:PRIMARY\s+KEY|FOREIGN\s+KEY|UNIQUE(?:\s+(?:KEY|INDEX))?|KEY|INDEX|CHECK)\b',seg,re.I)
            if con:
                cols=re.search(r'\(([^()]+)\)',seg)
                name=','.join(map(clean,cols[1].split(','))) if cols else ''
                if con[0].upper()!='CHECK':
                    emit('index',name,tab,con[0].upper(),pos)
            elif colmatch:
                name=clean(colmatch[1])
                constraints=[x.upper() for x in re.findall(r'\b(?:NOT NULL|PRIMARY KEY|UNIQUE|AUTO_INCREMENT|DEFAULT|GENERATED)\b',seg,re.I)]
                emit('field',name,tab,' '.join([colmatch[2]]+constraints),pos,source='DDL',dtype=colmatch[2])
            else:
                continue
            if fk:
                target=clean(fk[1])
                emit('relation',name,tab,'引用 '+target+'('+','.join(map(clean,fk[2].split(',')))+')',pos,target=target)
    for m in re.finditer(r'\bCREATE\s+(UNIQUE\s+)?INDEX\s+(?:IF\s+NOT\s+EXISTS\s+)?('+ID+r')\s+ON\s+('+QID+r')\s*\(([^();]+)\)',text,re.I):
        emit('index',clean(m[2]),clean(m[3]),('UNIQUE ' if m[1] else '')+'INDEX ('+', '.join(map(clean,m[4].split(',')))+')',m.start())
    for m in re.finditer(r'\b(ALTER|DROP|RENAME)\s+TABLE\s+(?:IF\s+EXISTS\s+)?('+QID+r')',text,re.I):
        emit('migration',clean(m[2]),'DDL',m[1].upper()+'，需按版本顺序复核',m.start())
    return out

def other(path,text):
    base=PurePosixPath(path).name
    low=base.lower()
    if low.endswith('.sql'):
        return sql(text)
    out=[]
    def add(kind,name,detail,line,owner=''):
        out.append(dict(kind=kind,name=name,line=line,detail=detail,owner=owner))
    if low.endswith('.xml') and '<mapper' in text and not re.search(r'<!ENTITY\b',text,re.I):
        doc=ET.fromstring(text)
        ns=doc.get('namespace','').split('.')[-1]
        for el in doc:
            op=el.tag.lower()
            if op not in {'insert','select','update','delete'}: continue
            key=clean(el.get('id'))
            body=' '.join(el.itertext())
            mm=re.search(r'<'+op+r'\b[^>]*?\bid\s*=\s*["\']'+re.escape(key)+r'["\']',text,re.I)
            row=text.count('\n',0,mm.start())+1 if mm else 1
            names=[clean(m[1]) for m in re.finditer(r'\b(?:FROM|JOIN|INTO|UPDATE)\s+('+QID+')',body,re.I)]
            add('query',key,op.upper()+' '+', '.join(dict.fromkeys(names))[:200],row,ns)
    if low.startswith('dockerfile'):
        add('deploy',base,'容器构建声明，不证明已上线',1)
    if low in ('pom.xml','pyproject.toml','setup.cfg','requirements.txt','build.gradle','build.gradle.kts','settings.gradle','setup.py'):
        add('build',base,'构建或依赖清单',1)
    if low.endswith(('.yaml','.yml','.properties','.conf','.toml','.ini')) or low.startswith('dockerfile'):
        services=None
        for i,line in enumerate(text.splitlines(),1):
            if line.lstrip().startswith('#'): continue
            match=re.match(r'^\s*kind:\s*(Deployment|StatefulSet|DaemonSet|Service|Job|CronJob|Ingress|Pod)\s*(?:#.*)?$',line,re.I)
            if match:
                add('deploy',match[1],'编排清单中的资源类型',i)
            if 'compose' in low:
                if re.match(r'^services:\s*(?:#.*)?$',line):
                    services=-1
                elif services is not None and line.strip():
                    level=len(line)-len(line.lstrip())
                    if not level:
                        services=None
                    elif services==-1: services=level
                    unit=re.match(r'^\s+([a-zA-Z0-9_.-]+):\s*(?:#.*)?$',line)
                    if level==services and unit: add('deploy',unit[1],'Compose 服务声明',i)
            key=re.match(r'^\s*([\w.-]{1,110})\s*[:=]',line)
            if key and re.search(r'(?i)timeout|retry|pool|circuit|health|roll|retention|thrott|concurrency|ratelimit|backoff|cache|replica|ttl|memory|quota|limit|liveness|readiness',key[1]):
                add('dfx',key[1],'配置键，需结合层级与环境核对',i)
    return out
