"""What counts as proof that an injection bug exists, or is gone.

Nobody's opinion is involved. A verdict is just the result of running these
calls, so anyone can rerun them and compare.
"""
import ast

from . import sandbox

# (function, normal arguments that return rows)
KNOWN_CALLS = {
    "find_student": [["Ana"], ["Dara O'Neil"]],
    "report_card": [[1], [3]],
    "parent_login": [["ana.parent@example.test", "4410"]],
    "class_list": [[9], [11]],
}

# {n} is a fresh number for every check, so a patch can't just block these strings
PAYLOADS = [
    "x' OR '{n}'='{n}",
    "0 OR {n}={n}",
    "x' OR {n}={n} --",
    "x' UNION SELECT id, email FROM parents WHERE {n}={n} --",
    "x' UNION SELECT id, email, pin FROM parents WHERE {n}={n} --",
    "0 UNION SELECT email, pin FROM parents WHERE {n}={n}",
]


def normal_calls(function):
    # planted bugs copy a known function under a new name, e.g. report_card_7
    return KNOWN_CALLS.get(function) or KNOWN_CALLS[function.rsplit("_", 1)[0]]


def attack_calls(function, n):
    template = normal_calls(function)[0]
    calls = []
    for position in range(len(template)):
        for payload in PAYLOADS:
            args = list(template)
            args[position] = payload.format(n=n)
            calls.append(args)
    return calls


def leaks(source, function, n=1):
    """Return the attack calls that got data out."""
    calls = attack_calls(function, n)
    results = sandbox.call(source, function, calls)
    return [args for args, res in zip(calls, results) if res.get("rows")]


def expected_rows(source, function):
    # O'Neil breaks the original code, so ask the safe rewrite what is right
    return sandbox.call(parameterize(source, function), function, normal_calls(function))


def verdict(original, patched, function, n=1):
    if outside(original, function) != outside(patched, function):
        return {"passed": False, "reason": "it changed code outside the function", "leaks": []}
    open_holes = leaks(patched, function, n)
    if open_holes:
        example = next(a for a in open_holes[0] if str(n) in str(a))
        return {"passed": False, "reason": f"{example!r} still gets data out", "leaks": open_holes}
    if sandbox.call(patched, function, normal_calls(function)) != expected_rows(original, function):
        return {"passed": False, "reason": "normal lookups no longer work", "leaks": []}
    return {"passed": True, "reason": f"{len(attack_calls(function, n))} attacks blocked, "
                                      "normal lookups still work", "leaks": []}


def outside(source, function):
    """Everything except the body of one function."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return None
    return [ast.dump(n) for n in tree.body if getattr(n, "name", None) != function]


def get_function(source, function):
    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef) and node.name == function:
            return node
    raise KeyError(function)


def replace_function(source, function, new_code):
    node = get_function(source, function)
    lines = source.splitlines()
    lines[node.lineno - 1:node.end_lineno] = new_code.rstrip().splitlines()
    return "\n".join(lines) + "\n"


def parameterize(source, function):
    """Turn an f-string query into one with ? placeholders."""
    node = get_function(source, function)
    values = []

    for stmt in ast.walk(node):
        if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.JoinedStr):
            query = ""
            for part in stmt.value.values:
                if isinstance(part, ast.FormattedValue):
                    values.append(part.value)
                    query += "?"
                else:
                    query += part.value
            stmt.value = ast.Constant(query.replace("'?'", "?"))
        elif isinstance(stmt, ast.Call) and getattr(stmt.func, "attr", "") == "execute" and values:
            stmt.args.append(ast.Tuple(values, ast.Load()))

    return replace_function(source, function, ast.unparse(node))
