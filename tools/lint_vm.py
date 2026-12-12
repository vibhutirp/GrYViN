"""Reject anything the onboard VM will not compile, before it costs $2,000."""
import ast, sys

BANNED = {
    ast.Lambda: "lambda", ast.ClassDef: "class", ast.Try: "try",
    ast.With: "with", ast.Delete: "del", ast.Assert: "assert",
    ast.Global: "global", ast.Nonlocal: "nonlocal", ast.Yield: "yield",
    ast.YieldFrom: "yield from", ast.AsyncFunctionDef: "async def",
    ast.ListComp: "comprehension", ast.DictComp: "comprehension",
    ast.SetComp: "comprehension", ast.GeneratorExp: "generator",
}
BANNED_AUG = {ast.FloorDiv: "//=", ast.Mod: "%=", ast.Pow: "**="}
ALLOWED_CALLS = {
    "abs", "fabs", "sqrt", "sin", "cos", "tan", "asin", "acos", "atan",
    "atan2", "hypot", "exp", "log", "log10", "pow", "floor", "ceil",
    "round", "radians", "degrees", "clamp", "min", "max", "sum", "len",
    "int", "float", "bool", "isnan", "isinf", "range", "get",
}
MAX_BYTES = 24576

def lint(path, entry):
    with open(path, "rb") as fh:
        src = fh.read()
    errs = []
    if len(src) > MAX_BYTES:
        errs.append(f"source {len(src)} B exceeds {MAX_BYTES} B")
    tree = ast.parse(src.decode())
    for node in ast.walk(tree):
        for cls, name in BANNED.items():
            if isinstance(node, cls):
                errs.append(f"line {getattr(node,'lineno','?')}: {name} is not supported")
        if isinstance(node, ast.Compare):
            for op in node.ops:
                if isinstance(op, (ast.Is, ast.IsNot)):
                    errs.append(f"line {node.lineno}: use == None / != None, not is")
        if isinstance(node, ast.AugAssign):
            for cls, name in BANNED_AUG.items():
                if isinstance(node.op, cls):
                    errs.append(f"line {node.lineno}: {name} is not supported")
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module]
            for m in mods:
                if m != "math":
                    errs.append(f"line {node.lineno}: import {m} is not allowed")
        if isinstance(node, ast.Call):
            f = node.func
            name = f.id if isinstance(f, ast.Name) else (f.attr if isinstance(f, ast.Attribute) else None)
            if name and name not in ALLOWED_CALLS:
                errs.append(f"line {node.lineno}: call to {name}() is not a VM builtin")
        if isinstance(node, (ast.List, ast.Dict)) and len(getattr(node, "elts", getattr(node, "keys", []))) > 256:
            errs.append(f"line {node.lineno}: literal longer than 256")
    if not any(isinstance(n, ast.FunctionDef) and n.name == entry for n in tree.body):
        errs.append(f"no top-level def {entry}(telem, mem)")
    return errs, len(src)

if __name__ == "__main__":
    path, entry = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "step"
    errs, n = lint(path, entry)
    if errs:
        print("\n".join(errs)); print(f"\n{len(errs)} problem(s)"); sys.exit(1)
    print(f"OK  ({n} B of {MAX_BYTES})")
