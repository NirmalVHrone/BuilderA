"""Built-in tools that ship with the platform and are seeded into the tool library."""

import ast
import math
import operator
from datetime import datetime, timezone

from langchain_core.tools import BaseTool, tool

from ..services.knowledge import fetch_url_text

MAX_TOOL_OUTPUT = 12000

# ---------------------------------------------------------------- calculator

_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
    ast.USub: operator.neg, ast.UAdd: operator.pos,
}
_FUNCS = {name: getattr(math, name) for name in ("sqrt", "log", "log10", "log2", "exp", "sin", "cos", "tan", "asin", "acos", "atan", "floor", "ceil", "factorial", "radians", "degrees")}
_FUNCS.update({"abs": abs, "round": round, "min": min, "max": max})
_CONSTS = {"pi": math.pi, "e": math.e}


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 1000:
            raise ValueError("exponent too large")
        return _OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Name) and node.id in _CONSTS:
        return _CONSTS[node.id]
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
        return _FUNCS[node.func.id](*[_eval(a) for a in node.args])
    raise ValueError(f"Unsupported expression: {ast.dump(node)[:80]}")


@tool
def calculator(expression: str) -> str:
    """Evaluate a math expression, e.g. '(12.5 * 4) / sqrt(16)'. Supports + - * / // % **, and functions sqrt, log, exp, sin, cos, tan, floor, ceil, round, abs, min, max, constants pi and e."""
    try:
        return str(_eval(ast.parse(expression, mode="eval")))
    except Exception as exc:  # noqa: BLE001
        return f"Error: {exc}"


@tool
def current_datetime() -> str:
    """Get the current date and time (UTC, ISO 8601) and weekday."""
    n = datetime.now(timezone.utc)
    return f"{n.isoformat()} ({n.strftime('%A')})"


@tool
def fetch_webpage(url: str) -> str:
    """Fetch a web page (or PDF) by URL and return its readable text content."""
    try:
        title, text = fetch_url_text(url)
    except Exception as exc:  # noqa: BLE001
        return f"Error fetching {url}: {exc}"
    if len(text) > MAX_TOOL_OUTPUT:
        text = text[:MAX_TOOL_OUTPUT] + "\n...[truncated]"
    return f"# {title}\n\n{text}"


BUILTIN_TOOLS: dict[str, BaseTool] = {
    "calculator": calculator,
    "current_datetime": current_datetime,
    "fetch_webpage": fetch_webpage,
}

BUILTIN_META: dict[str, tuple[str, str]] = {
    "calculator": ("Calculator", "Evaluate math expressions safely."),
    "current_datetime": ("Current date & time", "Returns the current UTC date, time and weekday."),
    "fetch_webpage": ("Fetch web page", "Fetch any URL and read its text content (HTML or PDF)."),
}


def get_builtin(key: str) -> BaseTool | None:
    return BUILTIN_TOOLS.get(key)

