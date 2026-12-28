"""Grade small Python algorithms with a bounded interpreter in a dedicated worker."""

from __future__ import annotations

import ast
import json
import operator
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
    ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt,
    ast.GtE: operator.ge, ast.Eq: operator.eq, ast.NotEq: operator.ne,
}
ALLOWED = (ast.Module, ast.FunctionDef, ast.arguments, ast.arg, ast.Name, ast.Load, ast.Store,
           ast.Return, ast.Assign, ast.AugAssign, ast.If, ast.For, ast.BinOp, ast.UnaryOp,
           ast.USub, ast.UAdd, ast.Compare, ast.Constant, *OPS)


def bounded(value: int) -> int:
    """Keep intermediate values within signed 64-bit arithmetic."""
    if type(value) is not int or not -(2**63) <= value < 2**63:
        raise ValueError
    return value


def parse_program(source: str) -> list[ast.stmt]:
    """Accept only the documented integer and list traversal language."""
    if not source.isascii() or len(source) > 1500:
        raise ValueError
    tree = ast.parse(source)
    fn, = tree.body
    if not isinstance(fn, ast.FunctionDef) or fn.name != "solve":
        raise ValueError
    args = fn.args
    if (fn.decorator_list or fn.returns or args.posonlyargs or args.defaults or args.kwonlyargs
            or args.vararg or args.kwarg or len(args.args) != 1 or args.args[0].arg != "xs"
            or args.args[0].annotation):
        raise ValueError
    for i, node in enumerate(ast.walk(tree)):
        if i >= 200 or not isinstance(node, ALLOWED):
            raise ValueError
        if isinstance(node, ast.Constant):
            bounded(node.value)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and node.id == "xs":
            raise ValueError
        if isinstance(node, ast.For) and (not isinstance(node.iter, ast.Name)
                                         or node.iter.id != "xs" or node.orelse):
            raise ValueError
    return fn.body


def interpret(body: list[ast.stmt], xs: list[int]) -> int:
    """Run one test in a fresh namespace without compiling or evaluating model code."""
    values: dict[str, int] = {}
    remaining = 5000

    def expr(node: ast.expr) -> int:
        if isinstance(node, ast.Name):
            return values[node.id]
        if isinstance(node, ast.Constant):
            return bounded(node.value)
        if isinstance(node, ast.UnaryOp):
            x = expr(node.operand)
            return bounded(-x if isinstance(node.op, ast.USub) else x)
        if isinstance(node, ast.BinOp):
            return bounded(OPS[type(node.op)](expr(node.left), expr(node.right)))
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            return int(OPS[type(node.ops[0])](expr(node.left), expr(node.comparators[0])))
        raise ValueError

    def block(nodes: list[ast.stmt]) -> int | None:
        nonlocal remaining
        for node in nodes:
            remaining -= 1
            if remaining < 0:
                raise ValueError
            if isinstance(node, ast.Return):
                return expr(node.value)
            if isinstance(node, ast.Assign) and len(node.targets) == 1:
                values[node.targets[0].id] = expr(node.value)
            elif isinstance(node, ast.AugAssign):
                name = node.target.id
                values[name] = bounded(OPS[type(node.op)](values[name], expr(node.value)))
            elif isinstance(node, ast.If):
                result = block(node.body if expr(node.test) else node.orelse)
                if result is not None:
                    return result
            elif isinstance(node, ast.For):
                for item in xs:
                    values[node.target.id] = bounded(item)
                    result = block(node.body)
                    if result is not None:
                        return result
            else:
                raise ValueError
        return None

    return bounded(block(body))


def worker() -> int:
    """Read a single JSON job and return only the number of passing cases."""
    try:
        source, cases = json.loads(sys.stdin.buffer.read(65536))
        body = parse_program(source)
        hits = sum(interpret(body, xs) == target for xs, target in cases)
        sys.stdout.write(str(hits))
        return 0
    except (ValueError, KeyError, SyntaxError, TypeError, ArithmeticError, RecursionError):
        sys.stdout.write("invalid")
        return 0


def grade_program(source: str, cases: list) -> tuple[float, str]:
    """Isolate parsing, enforce a deadline and never run the submitted program as Python."""
    if not cases or len(source) > 1500:
        return 0.0, "Expected a short solve(xs) function"
    if source.startswith("```python\n") and source.endswith("\n```"):
        source = source[10:-4]
    command = ([sys.executable, "--program-worker"] if getattr(sys, "frozen", False)
               else [sys.executable, "-I", "-B", "-S", str(Path(__file__).resolve())])
    from bench_runtime import BenchError

    try:
        with TemporaryDirectory() as directory:
            result = subprocess.run(command, input=json.dumps([source, cases]).encode(),
                                    cwd=directory, capture_output=True, timeout=10, check=False)
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise BenchError("Program grader failed or timed out") from exc
    if result.returncode == 0 and result.stdout == b"invalid":
        return 0.0, "Invalid syntax, unsupported operation or arithmetic limit"
    if result.returncode or not result.stdout.isdigit():
        raise BenchError("Program grader unavailable")
    hits = int(result.stdout)
    return float(hits == len(cases)), f"{hits}/{len(cases)} cases passed"


if __name__ == "__main__":
    raise SystemExit(worker())
