"""Recognize only complete, unambiguous groups of four compact values."""
import json
import re


def flat_rows(values):
    """Never infer a missing value, swap roles, coerce a reference, or flatten mixed rows."""
    if type(values) is not list or not 0 < len(values) <= 2000 or len(values) % 4:
        return None
    rows = []
    for i in range(0, len(values), 4):
        claim, limits, support, counter = values[i:i+4]
        if not (type(claim) is str and type(limits) is str and
                type(support) is list and type(counter) is list):
            return None
        rows.append(values[i:i+4])
    return rows


GAP = re.compile(r"[ \t]*")


def _repair_line(line, parser):
    """Only the top-level items bracket boundary may change. Keep all other fields intact."""
    def skip(pos):
        return GAP.match(line, pos).end()

    # Walk complete JSON members. Strings, nested objects and unknown keys are not repair targets.
    pos = 1
    while True:
        key, pos = parser.raw_decode(line, skip(pos))
        pos = skip(pos)
        if type(key) is not str or line[pos] != ":":
            return
        start = skip(pos+1)
        if key == "items":
            break
        _, pos = parser.raw_decode(line, start)
        pos = skip(pos)
        if line[pos] != ",":
            return
        pos += 1
    if line[start] != "[":
        return
    # A missing outer pair leaves adjacent four-value arrays, sometimes with one
    # outer bracket still present. Read only complete rows within this physical line.
    leading = line[skip(start+1)] == "["
    pos = skip(start+1) if leading else start
    values = []
    while True:
        try:
            row, pos = parser.raw_decode(line, pos)
        except json.JSONDecodeError:
            if leading or values:
                return
            # A flat list may lack its final bracket. Stop only at a complete
            # top-level field boundary or the object end, never at a broken value.
            pos = skip(start+1)
            while len(values) < 2000:
                value, end = parser.raw_decode(line, pos)
                values.append(value)
                pos = skip(end)
                if line[pos] == "}":
                    break
                if line[pos] != ",":
                    return
                next_pos = skip(pos+1)
                if len(values) % 4 == 0 and line[next_pos] == '"':
                    _, end = parser.raw_decode(line, next_pos)
                    if line[skip(end)] == ":":
                        break
                pos = next_pos
            if not flat_rows(values):
                return
            break
        if not flat_rows(row) or (len(row) != 4 and (leading or values)):
            return
        values.extend(row)
        if len(values) > 2000:
            return
        pos = skip(pos)
        if line[pos] != "," or line[skip(pos+1)] != "[":
            break
        if len(row) != 4:
            return
        pos = skip(pos+1)
    trailing = line[pos] == "]"
    if leading and trailing:
        return
    # Reparse the full object with the same duplicate-key checks. Leave items flat
    # until validation so all transports record the same correction.
    repaired = line[:start] + json.dumps(values) + line[pos+int(trailing):]
    obj, end = parser.raw_decode(repaired)
    if not repaired[end:].strip():
        return obj


def reply_at(text, start, parser):
    try:
        return parser.raw_decode(text, start)
    except json.JSONDecodeError:
        end = text.find("\n", start)
        if end < 0:
            end = len(text)
        try:
            obj = _repair_line(text[start:end], parser)
        except (json.JSONDecodeError, IndexError, RecursionError):
            obj = None
        if obj is not None:
            return obj, end
        raise
