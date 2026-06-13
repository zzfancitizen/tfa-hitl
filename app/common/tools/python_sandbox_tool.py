from __future__ import annotations

import ast
import asyncio
import contextlib
import io
import json
import logging
import time as _real_time
import types
from concurrent.futures import ThreadPoolExecutor

from langchain_core.tools import BaseTool, tool

import builtins as _builtins_module

logger = logging.getLogger(__name__)

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="sandbox")


_ALLOWED_MODULES: frozenset[str] = frozenset(
    {
        "collections",
        "datetime",
        "decimal",
        "fractions",
        "functools",
        "itertools",
        "json",
        "math",
        "re",
        "statistics",
        "string",
        "time",
    }
)

# Whitelisted ``time`` attributes. ``sleep`` is excluded because it would let
# a hallucinated ``time.sleep(N)`` block one of the 2 executor workers (DoS).
# ``tzset`` is excluded because it mutates process-global tzdata and would
# leak across sandbox runs. The remaining attrs are read-only / pure.
_SAFE_TIME_ATTRS: frozenset[str] = frozenset(
    {
        "time",
        "time_ns",
        "monotonic",
        "monotonic_ns",
        "perf_counter",
        "perf_counter_ns",
        "process_time",
        "process_time_ns",
        "gmtime",
        "localtime",
        "mktime",
        "strftime",
        "strptime",
        "struct_time",
        "altzone",
        "daylight",
        "timezone",
        "tzname",
    }
)


def _build_safe_time_module() -> types.ModuleType:
    mod = types.ModuleType("time")
    for attr in _SAFE_TIME_ATTRS:
        if hasattr(_real_time, attr):
            setattr(mod, attr, getattr(_real_time, attr))
    return mod


_SAFE_TIME = _build_safe_time_module()

_real_import = _builtins_module.__import__


def _safe_import(
    name: str,
    globals: dict[str, object] | None = None,
    locals: dict[str, object] | None = None,
    fromlist: tuple[str, ...] = (),
    level: int = 0,
) -> object:
    top_level = name.split(".")[0]
    if top_level not in _ALLOWED_MODULES:
        raise ImportError(f"Module '{name}' is not available in the sandbox")
    if top_level == "time":
        return _SAFE_TIME
    return _real_import(name, globals, locals, fromlist, level)


_SAFE_BUILTINS: dict[str, object] = {
    "abs": abs,
    "all": all,
    "any": any,
    "bin": bin,
    "bool": bool,
    "bytes": bytes,
    "callable": callable,
    "chr": chr,
    "complex": complex,
    "dict": dict,
    "divmod": divmod,
    "enumerate": enumerate,
    "filter": filter,
    "float": float,
    "format": format,
    "frozenset": frozenset,
    "hash": hash,
    "hex": hex,
    "int": int,
    "isinstance": isinstance,
    "issubclass": issubclass,
    "iter": iter,
    "len": len,
    "list": list,
    "map": map,
    "max": max,
    "min": min,
    "next": next,
    "oct": oct,
    "ord": ord,
    "pow": pow,
    "print": print,
    "range": range,
    "repr": repr,
    "reversed": reversed,
    "round": round,
    "set": set,
    "slice": slice,
    "sorted": sorted,
    "str": str,
    "sum": sum,
    "tuple": tuple,
    "zip": zip,
    "True": True,
    "False": False,
    "None": None,
    "__import__": _safe_import,
}


_DUNDER_DENYLIST: frozenset[str] = frozenset(
    {
        "__class__",
        "__subclasses__",
        "__mro__",
        "__globals__",
        "__builtins__",
        "__code__",
    }
)


def _scan_for_dunder(code: str) -> str | None:
    """Inspect the AST for dunder names that could enable reflection escapes.

    Returns the offending dunder string if found, else None. Catches both
    direct attribute access (``x.__class__``) and string-constant accesses
    that could be paired with a future ``getattr``-equivalent
    (``name = "__sub" + "classes__"``).

    AST inspection is the depth-of-defence layer: the yaml ``sandbox_denylist``
    substring scan in ``Enforcer.check_sandbox_code`` is the outer barrier.
    Substring-only scans miss ``__sub`` + ``classes__`` style splits; the AST
    visitor sees the joined ``Constant`` value, so even split literals are
    caught here.
    """
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr in _DUNDER_DENYLIST:
            return node.attr
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if node.value in _DUNDER_DENYLIST:
                return node.value
    return None


def _run_exec(code: str) -> tuple[str, str, bool]:
    forbidden = _scan_for_dunder(code)
    if forbidden is not None:
        return "", f"Error: forbidden pattern '{forbidden}' detected", False
    stdout_buf = io.StringIO()
    stderr_buf = io.StringIO()
    try:
        with (
            contextlib.redirect_stdout(stdout_buf),
            contextlib.redirect_stderr(stderr_buf),
        ):
            exec(code, {"__builtins__": _SAFE_BUILTINS})  # noqa: S102
        success = True
    except (RuntimeError, SyntaxError, NameError, TypeError, ValueError) as exc:
        stderr_buf.write(str(exc))
        success = False
    except Exception as exc:  # noqa: BLE001
        stderr_buf.write(str(exc))
        success = False
    return stdout_buf.getvalue(), stderr_buf.getvalue(), success


def create_python_sandbox_tool(
    *,
    agent_name: str = "",
    enforcer: object | None = None,
) -> BaseTool:
    from app.guardrails.enforcer import Enforcer

    _enforcer: Enforcer | None = enforcer if isinstance(enforcer, Enforcer) else None
    limits = _enforcer.config.enforcement.limits if _enforcer else None
    max_code_length = limits.sandbox_max_code_length if limits else 4000
    max_stdout_length = limits.sandbox_max_stdout_length if limits else 50_000
    exec_timeout = limits.sandbox_timeout_seconds if limits else 15.0

    @tool
    async def run_python_sandbox(code: str, requirements: str = "") -> str:
        """Execute a small, self-contained Python snippet and return its printed output."""

        logger.info(
            "tool.called",
            extra={
                "agent_name": agent_name,
                "used_tool": "run_python_sandbox",
                "tool_input": code[:500] if code else "",
            },
        )

        if not code:
            result = json.dumps({"stdout": "", "stderr": "", "success": True})
            logger.info(
                "tool.result",
                extra={
                    "agent_name": agent_name,
                    "used_tool": "run_python_sandbox",
                    "tool_output": result,
                    "success": True,
                },
            )
            return result

        if len(code) > max_code_length:
            result = json.dumps(
                {
                    "stdout": "",
                    "stderr": (
                        "The calculation is too large to run in a single step. "
                        "Please break it into smaller parts and try again."
                    ),
                    "success": False,
                }
            )
            logger.info(
                "tool.result",
                extra={
                    "agent_name": agent_name,
                    "used_tool": "run_python_sandbox",
                    "tool_output": result[:500],
                    "success": False,
                },
            )
            return result

        if _enforcer:
            from app.guardrails.types import GuardrailError

            try:
                _enforcer.check_sandbox_code(code)
            except GuardrailError as exc:
                result = json.dumps(
                    {
                        "stdout": "",
                        "stderr": f"Code not allowed: '{exc.violation.context.get('pattern', '')}' is not allowed in the sandbox.",
                        "success": False,
                    }
                )
                logger.info(
                    "tool.result",
                    extra={
                        "agent_name": agent_name,
                        "used_tool": "run_python_sandbox",
                        "tool_output": result[:500],
                        "success": False,
                    },
                )
                return result

        loop = asyncio.get_running_loop()
        try:
            stdout, stderr, success = await asyncio.wait_for(
                loop.run_in_executor(_executor, _run_exec, code),
                timeout=exec_timeout,
            )
        except asyncio.TimeoutError:
            result = json.dumps(
                {
                    "stdout": "",
                    "stderr": (
                        "The calculation took too long to complete. "
                        "Please simplify the computation or break it into smaller steps."
                    ),
                    "success": False,
                }
            )
            logger.info(
                "tool.result",
                extra={
                    "agent_name": agent_name,
                    "used_tool": "run_python_sandbox",
                    "tool_output": result[:500],
                    "success": False,
                },
            )
            return result

        stdout = stdout[:max_stdout_length]

        result = json.dumps({"stdout": stdout, "stderr": stderr, "success": success})
        logger.info(
            "tool.result",
            extra={
                "agent_name": agent_name,
                "used_tool": "run_python_sandbox",
                "tool_output": result[:500],
                "success": success,
            },
        )
        return result

    return run_python_sandbox
