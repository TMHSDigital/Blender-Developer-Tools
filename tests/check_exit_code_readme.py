"""Every nonzero product exit code must appear in that script's README table.

Product codes live in `return N` and literal `sys.exit(N)`, not in
`sys.exit(main())`. A regex over `sys.exit(` miscounts the tree (64 vs 58).

Detection (AST only):

- Integer literals on `return` in the file's own functions, plus literal
  `sys.exit(N)` and `raise SystemExit(N)`.
- Named codes resolve too: a module-level `NAME = <int>` constant
  (`return EXIT_CLIPPED`), a shared-helper constant
  (`gallery_framing.EXIT_FRAMING`), a shared-helper check call
  (`return gallery_framing.check_framing(...)` is 10), and a local name
  assigned from one (`fcode = gallery_framing.check_framing(...)`;
  `return fcode`). Helper codes are read from examples/gallery_*.py, not
  hardcoded. A `return name` that resolves to none of these is a pass-through
  of another function's result; that function's own returns are scanned.
- Local fail-style helpers resolve through their argument: a module
  function whose every `return` hands back one of its own parameters
  (`def fail(msg, code): ...; return code`) makes `return fail("...", 11)`
  code 11 (#360).
- Tuple returns resolve through their first element when it is a code:
  `return 9, objs, objs` and `return (fail("...", 11),) + none3`.
- `sys.exit(main())` and `sys.exit(name)` where `name` is assigned from a
  local function call (both headless templates: `exit_code = main()`) are
  harness pass-through, not unanalyzable.
- `sys.exit(1)` inside an `except` handler is the FATAL wrapper documented
  in CONTRIBUTING.md — not a named check.
- Scope: examples/, templates/, showcase/. tests/ and scripts/ are excluded.
- Anything else at a `sys.exit(...)` site is unanalyzable and fails.

README check applies to entry-point files (`if __name__ == "__main__"`).
Helpers such as examples/gallery_framing.py are still scanned for
unanalyzable sys.exit sites but have no product table of their own.

No exemption list, allowlist, or skip file.
"""
from __future__ import annotations

import ast
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCOPES = ("examples", "templates", "showcase")

TABLE_ROW_RE = re.compile(r"^\|\s*`?(\d+)`?\s*\|")
EXIT_HEADING_RE = re.compile(r"^#+\s+Exit codes\s*$", re.IGNORECASE)
HEADING_RE = re.compile(r"^#+\s+")


def relpath(path):
    return os.path.relpath(path, ROOT).replace("\\", "/")


def is_dunder_main(node):
    if not isinstance(node, ast.Compare) or len(node.ops) != 1:
        return False
    if not isinstance(node.ops[0], ast.Eq) or len(node.comparators) != 1:
        return False
    left, right = node.left, node.comparators[0]

    def is_name(n, ident):
        return isinstance(n, ast.Name) and n.id == ident

    def is_const(n, value):
        return isinstance(n, ast.Constant) and n.value == value

    return (
        (is_name(left, "__name__") and is_const(right, "__main__"))
        or (is_const(left, "__main__") and is_name(right, "__name__"))
    )


def int_literal(node):
    """Return an int if *node* is an integer literal, else None.

    ast.Constant(True) is a bool (subclass of int); skip it.
    """
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        inner = int_literal(node.operand)
        return None if inner is None else -inner
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    return None


def module_function_names(tree):
    names = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(node.name)
    return names


def passthrough_helpers(tree):
    """{func: (index, name)} for module functions whose every `return` hands
    back one of their own parameters unchanged, e.g. ``def fail(msg, code):
    print(...); return code``. A call to one is as static as the argument it
    passes through."""
    out = {}
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        params = [a.arg for a in node.args.args]
        rets = [r for r in ast.walk(node) if isinstance(r, ast.Return)]
        names = {r.value.id for r in rets if isinstance(r.value, ast.Name)}
        if rets and len(names) == 1 and all(isinstance(r.value, ast.Name) for r in rets):
            name = names.pop()
            if name in params:
                out[node.name] = (params.index(name), name)
    return out


def module_int_constants(tree):
    """Module-level `NAME = <int literal>` bindings."""
    consts = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1                 and isinstance(node.targets[0], ast.Name):
            code = int_literal(node.value)
            if code is not None:
                consts[node.targets[0].id] = code
    return consts


def load_helper_codes():
    """Exit codes of the shared render-gate helpers (examples/gallery_*.py).

    Returns ({(module, CONST): code}, {(module, func): code}) where func is a
    helper function whose non-zero return is a module constant.
    """
    consts, funcs = {}, {}
    base = os.path.join(ROOT, "examples")
    for name in sorted(os.listdir(base)):
        if not (name.startswith("gallery_") and name.endswith(".py")):
            continue
        mod = name[:-3]
        tree = ast.parse(open(os.path.join(base, name), encoding="utf-8").read())
        mconsts = module_int_constants(tree)
        for k, v in mconsts.items():
            consts[(mod, k)] = v
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                for r in ast.walk(node):
                    if isinstance(r, ast.Return) and isinstance(r.value, ast.Name)                             and mconsts.get(r.value.id):
                        funcs[(mod, node.name)] = mconsts[r.value.id]
    return consts, funcs


HELPER_CONSTS, HELPER_FUNCS = load_helper_codes()


def _dotted(node):
    """('mod', 'attr') for `mod.attr`, else None."""
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        return (node.value.id, node.attr)
    return None


def is_passthrough_call(node, func_names):
    """sys.exit(main()) — Call of a function defined in this module."""
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in func_names
    )


class ExitVisitor(ast.NodeVisitor):
    def __init__(self, func_names, consts=None, helpers=None):
        self.func_names = func_names
        self.consts = consts or {}
        self.helpers = helpers or {}
        self.stack = []
        self.scope_binds = [{}]
        self.code_binds = [{}]  # name -> code, per function scope
        self.literals = []  # (code, lineno)
        self.unanalyzable = []  # (lineno, snippet)

    def _push_scope(self):
        self.scope_binds.append({})
        self.code_binds.append({})

    def _pop_scope(self):
        self.scope_binds.pop()
        self.code_binds.pop()

    def resolve_code(self, node):
        """Exit code a returned/exited expression names, or None if not static."""
        code = int_literal(node)
        if code is not None:
            return code
        if isinstance(node, ast.Name):
            for binds in reversed(self.code_binds):
                if node.id in binds:
                    return binds[node.id]
            return self.consts.get(node.id)
        dotted = _dotted(node)
        if dotted in HELPER_CONSTS:
            return HELPER_CONSTS[dotted]
        if isinstance(node, ast.Tuple) and node.elts:
            return self.resolve_code(node.elts[0])
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add)                 and isinstance(node.left, ast.Tuple):
            return self.resolve_code(node.left)
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in self.helpers:
                index, name = self.helpers[node.func.id]
                for kw in node.keywords:
                    if kw.arg == name:
                        return self.resolve_code(kw.value)
                if index < len(node.args):
                    return self.resolve_code(node.args[index])
                return None
            return HELPER_FUNCS.get(_dotted(node.func))
        return None

    def _bind(self, name, from_func):
        self.scope_binds[-1][name] = from_func

    def _bound_func(self, name):
        for binds in reversed(self.scope_binds):
            if name in binds:
                return binds[name]
        return None

    def _in_except(self):
        return any(isinstance(n, ast.ExceptHandler) for n in self.stack)

    def generic_visit(self, node):
        self.stack.append(node)
        super().generic_visit(node)
        self.stack.pop()

    def visit_FunctionDef(self, node):
        self._push_scope()
        self.generic_visit(node)
        self._pop_scope()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Assign(self, node):
        if isinstance(node.value, ast.Call) and _dotted(node.value.func) in HELPER_FUNCS:
            code = HELPER_FUNCS[_dotted(node.value.func)]
            for target in node.targets:
                if isinstance(target, ast.Name):
                    self.code_binds[-1][target.id] = code
        if is_passthrough_call(node.value, self.func_names):
            func_id = node.value.func.id
            for target in node.targets:
                if isinstance(target, ast.Name):
                    self._bind(target.id, func_id)
        self.generic_visit(node)

    def visit_AnnAssign(self, node):
        if node.value is not None and is_passthrough_call(node.value, self.func_names):
            if isinstance(node.target, ast.Name):
                self._bind(node.target.id, node.value.func.id)
        self.generic_visit(node)

    def visit_Return(self, node):
        if node.value is not None:
            code = self.resolve_code(node.value)
            if code is not None:
                self.literals.append((code, node.lineno))
        self.generic_visit(node)

    def visit_Raise(self, node):
        exc = node.exc
        if isinstance(exc, ast.Call) and isinstance(exc.func, ast.Name)                 and exc.func.id == "SystemExit":
            if len(exc.args) == 1 and not exc.keywords:
                code = self.resolve_code(exc.args[0])
                if code is not None:
                    self.literals.append((code, node.lineno))
                elif not is_passthrough_call(exc.args[0], self.func_names):
                    self.unanalyzable.append((node.lineno, ast.unparse(node)))
        self.generic_visit(node)

    def visit_Call(self, node):
        if not (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "exit"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "sys"
        ):
            self.generic_visit(node)
            return

        snippet = ast.unparse(node)
        lineno = node.lineno
        if len(node.args) != 1 or node.keywords:
            self.unanalyzable.append((lineno, snippet))
            self.generic_visit(node)
            return

        arg = node.args[0]
        code = self.resolve_code(arg)
        if code is not None:
            if code == 1 and self._in_except():
                self.generic_visit(node)
                return
            self.literals.append((code, lineno))
            self.generic_visit(node)
            return

        if is_passthrough_call(arg, self.func_names):
            self.generic_visit(node)
            return

        if isinstance(arg, ast.Name) and self._bound_func(arg.id):
            self.generic_visit(node)
            return

        self.unanalyzable.append((lineno, snippet))
        self.generic_visit(node)


def exit_code_sites(tree):
    """How many places return or exit with each static code: the one resolver
    behind this gate and check_smoke_catalog's shared-exit check (#603).

    Follows literals, module constants, helper constants, pass-through
    helpers (``return fail("msg", 4)``), names bound from helpers, tuples
    (``return fail(...), None``) and ``(fail(...),) + none2``.
    """
    from collections import Counter
    visitor = ExitVisitor(module_function_names(tree), module_int_constants(tree),
                          passthrough_helpers(tree))
    visitor.visit(tree)
    return Counter(code for code, _line in visitor.literals)


def has_dunder_main(tree):
    for node in tree.body:
        if isinstance(node, ast.If) and is_dunder_main(node.test):
            return True
    return False


def readme_table_codes(text):
    codes = set()
    in_section = False
    for line in text.splitlines():
        if EXIT_HEADING_RE.match(line):
            in_section = True
            continue
        if in_section and HEADING_RE.match(line):
            break
        if not in_section:
            continue
        match = TABLE_ROW_RE.match(line)
        if match:
            codes.add(int(match.group(1)))
    return codes


# --- reserved codes in examples/ (#473) --------------------------------------
# 2 is argparse's usage exit; 10 and 11 are the shared render gates
# (gallery_framing.EXIT_FRAMING, gallery_asset_quality.EXIT_ASSET_QUALITY).
# An example may not spend them on its own checks: an overloaded code makes a
# falsifier impossible to target (2 is banned as one) or misattributes it.
RESERVED = {
    2: (re.compile(r"argparse|usage", re.I), "argparse / usage"),
    10: (re.compile(r"framing", re.I), "the gallery framing gate"),
    11: (re.compile(r"asset[- ]quality|quality floor", re.I), "the asset-quality gate"),
}
ALSO_RE = re.compile(r"\balso\b", re.I)
TABLE_TEXT_RE = re.compile(r"^\|\s*`?(\d+)`?\s*\|(.*)\|\s*$")


def readme_table_rows(text):
    """{code: meaning text} for the Exit codes table."""
    rows = {}
    in_section = False
    for line in text.splitlines():
        if EXIT_HEADING_RE.match(line):
            in_section = True
            continue
        if in_section and HEADING_RE.match(line):
            break
        if in_section:
            match = TABLE_TEXT_RE.match(line)
            if match:
                rows[int(match.group(1))] = match.group(2).strip()
    return rows


def reserved_row_errors(rows, readme_rel, codes=None):
    errors = []
    for code, (pattern, meaning) in RESERVED.items():
        if codes is not None and code not in codes:
            continue
        text = rows.get(code)
        if text is None:
            continue
        if not pattern.search(text) or ALSO_RE.search(text):
            errors.append(
                f"{readme_rel}: exit {code} is reserved for {meaning} in examples/; "
                f"the row reads {text!r} (renumber the example's own check)"
            )
    return errors


def literal_reserved_sites(tree, helpers):
    """(lineno, code) for a bare integer 2/10/11 at an exit site. The gates'
    codes must come from the helper (its constant or its check call), so a
    literal 10 or 11 is an example spending a reserved code on its own check."""
    def literal_of(node):
        code = int_literal(node)
        if code is not None:
            return code
        if isinstance(node, ast.Tuple) and node.elts:
            return literal_of(node.elts[0])
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add) \
                and isinstance(node.left, ast.Tuple):
            return literal_of(node.left)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id in helpers:
            index, name = helpers[node.func.id]
            for kw in node.keywords:
                if kw.arg == name:
                    return literal_of(kw.value)
            if index < len(node.args):
                return literal_of(node.args[index])
        return None

    sites = []
    for node in ast.walk(tree):
        expr = None
        if isinstance(node, ast.Return) and node.value is not None:
            expr = node.value
        elif isinstance(node, ast.Call) and _dotted(node.func) == ("sys", "exit") \
                and len(node.args) == 1:
            expr = node.args[0]
        if expr is None:
            continue
        code = literal_of(expr)
        if code in RESERVED:
            sites.append((node.lineno, code))
    return sites


def iter_py():
    for scope in SCOPES:
        base = os.path.join(ROOT, scope)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for name in filenames:
                if name.endswith(".py"):
                    yield os.path.join(dirpath, name)


def check_file(path):
    errors = []
    rel = relpath(path)
    src = open(path, encoding="utf-8").read()
    try:
        tree = ast.parse(src, filename=rel)
    except SyntaxError as exc:
        errors.append(f"{rel}: cannot parse: {exc}")
        return errors

    visitor = ExitVisitor(module_function_names(tree), module_int_constants(tree),
                          passthrough_helpers(tree))
    visitor.visit(tree)

    for lineno, snippet in visitor.unanalyzable:
        errors.append(
            f"{rel}:{lineno}: unanalyzable exit code: {snippet}"
        )

    if not has_dunder_main(tree):
        return errors

    if rel.startswith("examples/"):
        for lineno, code in literal_reserved_sites(tree, passthrough_helpers(tree)):
            errors.append(
                f"{rel}:{lineno}: literal exit {code} is reserved in examples/ "
                f"({RESERVED[code][1]}); renumber the check, or return the "
                f"helper's constant / check call for a gate"
            )
        readme = os.path.join(os.path.dirname(path), "README.md")
        if os.path.isfile(readme):
            rows = readme_table_rows(open(readme, encoding="utf-8").read())
            errors.extend(reserved_row_errors(rows, relpath(readme)))
    elif rel.startswith("templates/"):
        # Templates are copied into CI pipelines, where exit 2 must mean a bad
        # invocation and nothing else (#490). 10 and 11 are example-gallery
        # gates, so only 2 is reserved here.
        for lineno, code in literal_reserved_sites(tree, passthrough_helpers(tree)):
            if code == 2:
                errors.append(
                    f"{rel}:{lineno}: literal exit 2 is argparse's usage exit; "
                    "give this check its own code"
                )
        readme = os.path.join(os.path.dirname(path), "README.md")
        if os.path.isfile(readme):
            rows = readme_table_rows(open(readme, encoding="utf-8").read())
            errors.extend(reserved_row_errors(rows, relpath(readme), codes={2}))

    nonzero = {}
    for code, lineno in visitor.literals:
        if code == 0:
            continue
        nonzero.setdefault(code, lineno)

    if not nonzero:
        return errors

    readme = os.path.join(os.path.dirname(path), "README.md")
    if not os.path.isfile(readme):
        listed = ", ".join(f"{c} (line {nonzero[c]})" for c in sorted(nonzero))
        errors.append(
            f"{rel}: nonzero product codes {listed} but no sibling README.md"
        )
        return errors

    table = readme_table_codes(open(readme, encoding="utf-8").read())
    readme_rel = relpath(readme)
    if not table:
        errors.append(
            f"{rel}: {readme_rel} has no Exit codes table"
        )
        return errors

    for code, lineno in sorted(nonzero.items()):
        if code not in table:
            errors.append(
                f"{rel}:{lineno}: return/exit {code} is not in the {readme_rel} exit table"
            )
    return errors


def main(argv):
    extra = argv[1:]
    paths = list(iter_py())
    for item in extra:
        paths.append(item if os.path.isabs(item) else os.path.join(ROOT, item))

    errors = []
    seen = set()
    for path in paths:
        if path in seen:
            continue
        seen.add(path)
        if not os.path.isfile(path):
            errors.append(f"missing scan path {relpath(path)}")
            continue
        errors.extend(check_file(path))

    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1
    print("exit-code README checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
