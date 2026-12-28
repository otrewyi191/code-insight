"""Read whole replies, never turn an embedded finding into a reply."""
import json
import re

from swarm_compact import reply_at
from swarm_protocol import ReplyError, decoder, require


def prefix_task(text, start, parser):
    """Use only decoded, top-level keys before the syntax error, and only to locate a failure."""
    at = start + 1
    seen = set()
    try:
        while True:
            at = SPACE.match(text, at).end()
            name, at = parser.raw_decode(text, at)
            if type(name) is not str or name in seen:
                return None
            seen.add(name)
            at = SPACE.match(text, at).end()
            if text[at] != ":":
                return None
            value, at = parser.raw_decode(text, SPACE.match(text, at+1).end())
            if name == "task_id":
                return value if type(value) is str else None
            at = SPACE.match(text, at).end()
            if text[at] != ",":
                return None
            at += 1
    except (IndexError, ValueError, RecursionError):
        return None


SPACE = re.compile(r"[ \t\n\r]*")
NEXT_REPLY = re.compile(r"(?m)^\{")


def transcript(text, keys, data, issues=None, source=1):
    """Maintain strict envelope checks. With an issue sink, resume at a new response line."""
    parser = decoder()
    offset = count = 0
    while True:
        start = text.find("{", offset)
        if start < 0:
            break
        try:
            obj, offset = reply_at(text, start, parser)
        except json.JSONDecodeError as e:
            if issues is None:
                raise ValueError(f"原始回答第 {e.lineno} 行、第 {e.colno} 列 JSON 无效") from None
            require(len(issues) < 500, "原始回答含过多损坏的 JSON，请分批检查输入")
            key = prefix_task(text, start, parser)
            # Only an unindented new record is a recovery boundary. Never walk
            # arbitrary inner braces in a damaged reply to find a candidate.
            match = NEXT_REPLY.search(text, start+1)
            line, column = e.lineno, e.colno
            if match and e.pos >= match.start():
                # A missing closing delimiter can make the decoder blame the next valid line.
                end = match.start()-1
                line = text.count("\n",0,end)+1
                column = end - text.rfind("\n",0,end)
            problem = dict(source=source, line=line, column=column)
            if key is not None:
                require(key in keys and key not in data, "损坏回包的任务编号非本批或重复，未提交本批")
                problem["task_id"] = key
                data[key] = ReplyError("format", f"json[{line},{column}]")
            issues.append(problem)
            count += 1
            if not match:
                break
            offset = match.end()-1
            continue
        except (UnicodeError, RecursionError):
            raise ValueError("原始回答编码或嵌套无效") from None
        key = obj.get("task_id")
        require(type(key) is str and key in keys, "原始回答包含无任务编号或非本批 JSON，未提交本批")
        require(key not in data, "原始回答中同一任务重复，未提交本批")
        data[key] = obj
        count += 1
    require(count, "原始回答没有 JSON 对象，未提交本批")
