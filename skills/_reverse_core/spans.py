import ast
import re
def _python(text):
    stack = [(ast.parse(text), "")]
    while stack:
        node, prefix = stack.pop()
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            name = prefix + node.name
            if not isinstance(node, ast.ClassDef):
                first = min([node.lineno] + [d.lineno for d in node.decorator_list])
                yield first, node.end_lineno or node.lineno, name
            prefix = name + "."
        stack.extend((child, prefix) for child in ast.iter_child_nodes(node))


_JAVA = re.compile(r'//[^\r\n]*|/\*[\s\S]*?(?:\*/|\Z)|"""[\s\S]*?(?:"""|\Z)|'
                   r'"(?:\\.|[^"\\\r\n])*"|\'(?:\\.|[^\'\\\r\n])*\'|[\w$]+|[^\s]')
_SKIP = {"if", "for", "while", "switch", "catch", "try", "new", "synchronized", "return",
         "assert", "throw", "super", "this"}


def _java(text):
    # Only declarations immediately inside a named type. Exclude comments, strings,
    # anonymous classes, control blocks, calls, ambiguous overloads and single-line collisions.
    words, lines = [], []
    prev = 0
    line = 1
    for m in _JAVA.finditer(text):
        line += text.count("\n", prev, m.start())
        prev = m.start()
        if m[0].startswith(("//", "/*", '"', "'")):
            continue
        words.append(m[0])
        lines.append(line)
    stack, parens, closed = [], [], {}
    begin = 0
    for i, token in enumerate(words):
        if token == "(":
            parens.append(i)
        elif token == ")" and parens:
            closed[i] = parens.pop()
        elif token == ";":
            begin = i+1
        elif token == "{":
            typename = ""
            fn = None
            for j in range(begin, i-1):
                if words[j] in {"class", "enum", "record", "interface"} and (
                        j == 0 or words[j-1] != ".") and re.fullmatch(r"[\w$]+", words[j+1]):
                    typename = words[j+1]
                    break
            if not typename and stack and stack[-1][0]:
                end = i-1
                if words[end] != ")":
                    if "throws" in words[begin:i]:
                        end = words.index("throws", begin, i)-1
                    else:
                        end = -1
                j = closed.get(end, -1)-1
                if (j >= begin and words[j] not in _SKIP and re.fullmatch(r"[\w$]+", words[j])
                        and (j == begin or words[j-1] not in {"new", ".", "@"})):
                    owner = ".".join(name for name, _ in stack if name)
                    fn = (lines[begin], owner+"."+words[j])
            stack.append((typename, fn))
            begin = i+1
        elif token == "}":
            if stack:
                _, fn = stack.pop()
                if fn:
                    yield fn[0], lines[i], fn[1]
            begin = i+1
