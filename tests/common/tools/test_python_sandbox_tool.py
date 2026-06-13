from __future__ import annotations

import json
import unittest

from app.common.tools import create_python_sandbox_tool  # noqa: E402
from app.guardrails.enforcer import Enforcer


def _make_sandbox_tool():
    return create_python_sandbox_tool(enforcer=Enforcer.from_yaml())


class PythonSandboxToolImportTests(unittest.TestCase):
    def test_create_python_sandbox_tool_is_importable(self) -> None:
        self.assertTrue(callable(create_python_sandbox_tool))


class PythonSandboxExecutionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tool = create_python_sandbox_tool()

    async def test_simple_arithmetic_stdout(self) -> None:
        result = await self.tool.ainvoke({"code": "print(2+2)"})
        data = json.loads(result)
        self.assertIn("4", data["stdout"])
        self.assertTrue(data["success"])

    async def test_empty_code_returns_success(self) -> None:
        result = await self.tool.ainvoke({"code": ""})
        data = json.loads(result)
        self.assertTrue(data["success"])
        self.assertEqual("", data["stdout"])

    async def test_multiline_code_executes(self) -> None:
        code = "x = 3\ny = 7\nprint(x * y)"
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertTrue(data["success"])
        self.assertIn("21", data["stdout"])

    async def test_string_formatting(self) -> None:
        code = 'name = "world"\nprint(f"hello {name}")'
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertTrue(data["success"])
        self.assertIn("hello world", data["stdout"])

    async def test_list_comprehension(self) -> None:
        code = "print([x**2 for x in range(5)])"
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertTrue(data["success"])
        self.assertIn("[0, 1, 4, 9, 16]", data["stdout"])

    async def test_requirements_param_ignored(self) -> None:
        result = await self.tool.ainvoke(
            {"code": "print('ok')", "requirements": "nonexistent-pkg"}
        )
        data = json.loads(result)
        self.assertTrue(data["success"])
        self.assertIn("ok", data["stdout"])

    async def test_multiple_print_statements(self) -> None:
        code = "print('a')\nprint('b')\nprint('c')"
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertTrue(data["success"])
        self.assertIn("a", data["stdout"])
        self.assertIn("b", data["stdout"])
        self.assertIn("c", data["stdout"])

    async def test_return_value_not_captured(self) -> None:
        result = await self.tool.ainvoke({"code": "42"})
        data = json.loads(result)
        self.assertTrue(data["success"])
        self.assertEqual("", data["stdout"])


class PythonSandboxErrorHandlingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tool = create_python_sandbox_tool()

    async def test_zero_division_returns_failure(self) -> None:
        result = await self.tool.ainvoke({"code": "1/0"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("division by zero", data["stderr"])

    async def test_syntax_error_returns_failure(self) -> None:
        result = await self.tool.ainvoke({"code": "def ("})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertTrue(len(data["stderr"]) > 0)

    async def test_name_error_returns_failure(self) -> None:
        result = await self.tool.ainvoke({"code": "print(undefined_var)"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("undefined_var", data["stderr"])

    async def test_type_error_returns_failure(self) -> None:
        result = await self.tool.ainvoke({"code": "'a' + 1"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertTrue(len(data["stderr"]) > 0)

    async def test_key_error_returns_failure(self) -> None:
        result = await self.tool.ainvoke({"code": "d = {}\nprint(d['missing'])"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("missing", data["stderr"])

    async def test_index_error_returns_failure(self) -> None:
        result = await self.tool.ainvoke({"code": "[][0]"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertTrue(len(data["stderr"]) > 0)

    async def test_partial_stdout_before_error(self) -> None:
        code = "print('before')\n1/0"
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("before", data["stdout"])
        self.assertIn("division by zero", data["stderr"])


class PythonSandboxDenylistTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tool = _make_sandbox_tool()

    async def test_denied_os_import(self) -> None:
        result = await self.tool.ainvoke({"code": "import os"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_sys_import(self) -> None:
        result = await self.tool.ainvoke({"code": "import sys"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_subprocess(self) -> None:
        result = await self.tool.ainvoke({"code": "import subprocess"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_open(self) -> None:
        result = await self.tool.ainvoke({"code": "open('test.txt')"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_dunder_import(self) -> None:
        result = await self.tool.ainvoke({"code": "__import__('os')"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_globals(self) -> None:
        result = await self.tool.ainvoke({"code": "print(globals)"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_locals(self) -> None:
        result = await self.tool.ainvoke({"code": "print(locals)"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_vars(self) -> None:
        result = await self.tool.ainvoke({"code": "vars(int)"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_getattr(self) -> None:
        result = await self.tool.ainvoke({"code": "getattr(int, '__name__')"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_setattr(self) -> None:
        result = await self.tool.ainvoke({"code": "setattr(int, 'x', 1)"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_delattr(self) -> None:
        result = await self.tool.ainvoke({"code": "delattr(int, 'x')"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_compile(self) -> None:
        result = await self.tool.ainvoke({"code": "compile('x=1', '<str>', 'exec')"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_code_exceeds_max_length(self) -> None:
        long_code = "x = 1\n" * 1200
        result = await self.tool.ainvoke({"code": long_code})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("too large", data["stderr"])

    async def test_denied_pathlib_import(self) -> None:
        result = await self.tool.ainvoke({"code": "import pathlib"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_shutil_import(self) -> None:
        result = await self.tool.ainvoke({"code": "import shutil"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_tempfile_import(self) -> None:
        result = await self.tool.ainvoke({"code": "import tempfile"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_io_import(self) -> None:
        result = await self.tool.ainvoke({"code": "import io"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_from_pathlib_import(self) -> None:
        result = await self.tool.ainvoke({"code": "from pathlib import Path"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_write_text(self) -> None:
        result = await self.tool.ainvoke({"code": "p.write_text('hello')"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_write_bytes(self) -> None:
        result = await self.tool.ainvoke({"code": "p.write_bytes(b'hello')"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_import_csv(self) -> None:
        result = await self.tool.ainvoke({"code": "import csv"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_import_pickle(self) -> None:
        result = await self.tool.ainvoke({"code": "import pickle"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])

    async def test_denied_import_shelve(self) -> None:
        result = await self.tool.ainvoke({"code": "import shelve"})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not allowed", data["stderr"])


class PythonSandboxLimitsTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tool = _make_sandbox_tool()

    async def test_stdout_truncated_at_max_length(self) -> None:
        code = "print('x' * 60000)"
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertTrue(data["success"])
        self.assertLessEqual(len(data["stdout"]), 50_001)

    async def test_code_at_exact_max_length_allowed(self) -> None:
        code = "x=1\n" + " " * (6000 - 4)
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertTrue(data["success"])

    async def test_code_one_over_max_length_rejected(self) -> None:
        code = "x" * 6001
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("too large", data["stderr"])


class PythonSandboxLoggingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tool = _make_sandbox_tool()

    async def test_logs_tool_called_on_success(self) -> None:
        with self.assertLogs(
            "app.common.tools.python_sandbox_tool", level="INFO"
        ) as cm:
            await self.tool.ainvoke({"code": "print(1)"})
        messages = [r.message for r in cm.records]
        self.assertIn("tool.called", messages)

    async def test_logs_tool_result_on_success(self) -> None:
        with self.assertLogs(
            "app.common.tools.python_sandbox_tool", level="INFO"
        ) as cm:
            await self.tool.ainvoke({"code": "print(1)"})
        messages = [r.message for r in cm.records]
        self.assertIn("tool.result", messages)

    async def test_logs_used_tool_field(self) -> None:
        with self.assertLogs(
            "app.common.tools.python_sandbox_tool", level="INFO"
        ) as cm:
            await self.tool.ainvoke({"code": "print(1)"})
        extras = [getattr(r, "used_tool", None) for r in cm.records]
        self.assertIn("run_python_sandbox", extras)

    async def test_logs_tool_called_on_denied_code(self) -> None:
        with self.assertLogs(
            "app.common.tools.python_sandbox_tool", level="INFO"
        ) as cm:
            await self.tool.ainvoke({"code": "import os"})
        messages = [r.message for r in cm.records]
        self.assertIn("tool.called", messages)

    async def test_logs_success_false_on_denied_code(self) -> None:
        with self.assertLogs(
            "app.common.tools.python_sandbox_tool", level="INFO"
        ) as cm:
            await self.tool.ainvoke({"code": "import os"})
        result_records = [r for r in cm.records if r.message == "tool.result"]
        self.assertTrue(len(result_records) > 0)
        self.assertFalse(getattr(result_records[0], "success", True))


class PythonSandboxTimeoutTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tool = _make_sandbox_tool()

    async def test_timeout_returns_failure_with_message(self) -> None:
        import asyncio
        from unittest.mock import patch

        async def _raise_timeout(*args: object, **kwargs: object) -> None:
            raise asyncio.TimeoutError

        with patch("asyncio.wait_for", side_effect=_raise_timeout):
            result = await self.tool.ainvoke({"code": "print(1)"})

        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("too long", data["stderr"])
        self.assertEqual("", data["stdout"])


class PythonSandboxAllowedImportTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tool = _make_sandbox_tool()

    async def test_datetime_import_allowed(self) -> None:
        code = "from datetime import date\nprint(date(2026, 5, 1))"
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertTrue(data["success"])
        self.assertIn("2026-05-01", data["stdout"])

    async def test_datetime_module_import_allowed(self) -> None:
        code = "import datetime\nprint(datetime.date(2026, 5, 1))"
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertTrue(data["success"])
        self.assertIn("2026-05-01", data["stdout"])

    async def test_math_import_allowed(self) -> None:
        code = "import math\nprint(math.sqrt(16))"
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertTrue(data["success"])
        self.assertIn("4.0", data["stdout"])

    async def test_json_import_allowed(self) -> None:
        code = 'import json\nprint(json.dumps({"a": 1}))'
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertTrue(data["success"])
        self.assertIn('"a"', data["stdout"])

    async def test_collections_import_allowed(self) -> None:
        code = "from collections import Counter\nprint(Counter('aab'))"
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertTrue(data["success"])
        self.assertIn("a", data["stdout"])

    async def test_decimal_import_allowed(self) -> None:
        code = "from decimal import Decimal\nprint(Decimal('3.14'))"
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertTrue(data["success"])
        self.assertIn("3.14", data["stdout"])

    async def test_re_import_allowed(self) -> None:
        code = "import re\nprint(re.findall(r'\\d+', 'abc123def456'))"
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertTrue(data["success"])
        self.assertIn("123", data["stdout"])

    async def test_blocked_module_via_safe_import(self) -> None:
        code = "import array"
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not available", data["stderr"])

    async def test_blocked_ctypes_via_safe_import(self) -> None:
        code = "import ctypes"
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("not available", data["stderr"])


class PythonSandboxTimeModuleTests(unittest.IsolatedAsyncioTestCase):
    """Bug #9: ``time`` module is allowed but shielded.

    ``datetime`` lazy-imports ``time`` for any tz-aware operation; without
    ``time`` available, ``datetime.fromtimestamp(ms, tz=...)`` raises. The fix
    adds ``time`` to the allowlist and exposes a ModuleType wrapper that
    omits ``sleep`` (DoS surface against the 2-worker executor) and ``tzset``
    (process-global tzdata mutation).
    """

    def setUp(self) -> None:
        self.tool = _make_sandbox_tool()

    async def test_import_time_succeeds(self) -> None:
        result = await self.tool.ainvoke({"code": "import time\nprint('ok')"})
        data = json.loads(result)
        self.assertTrue(data["success"], msg=data.get("stderr", ""))
        self.assertIn("ok", data["stdout"])

    async def test_datetime_fromtimestamp_naive_succeeds(self) -> None:
        code = (
            "from datetime import datetime\n"
            "print(datetime.fromtimestamp(1748275200).strftime('%Y'))"
        )
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertTrue(data["success"], msg=data.get("stderr", ""))
        self.assertIn("2025", data["stdout"])

    async def test_datetime_fromtimestamp_with_utc_tz_succeeds(self) -> None:
        code = (
            "from datetime import datetime, timezone\n"
            "print(datetime.fromtimestamp(1748275200, tz=timezone.utc)"
            ".strftime('%Y-%m-%d'))"
        )
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertTrue(data["success"], msg=data.get("stderr", ""))
        self.assertIn("2025-05-26", data["stdout"])

    async def test_datetime_now_with_utc_tz_succeeds(self) -> None:
        code = (
            "from datetime import datetime, timezone\n"
            "print(bool(datetime.now(tz=timezone.utc).tzinfo))"
        )
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertTrue(data["success"], msg=data.get("stderr", ""))
        self.assertIn("True", data["stdout"])

    async def test_time_time_callable(self) -> None:
        code = "import time\nprint(time.time() > 0)"
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertTrue(data["success"], msg=data.get("stderr", ""))
        self.assertIn("True", data["stdout"])

    async def test_time_strftime_callable(self) -> None:
        code = "import time\nprint(time.strftime('%Y', time.gmtime(1748275200)))"
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertTrue(data["success"], msg=data.get("stderr", ""))
        self.assertIn("2025", data["stdout"])

    async def test_time_sleep_is_blocked(self) -> None:
        code = "import time\ntime.sleep(0.01)"
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("sleep", data["stderr"])

    async def test_from_time_import_sleep_is_blocked(self) -> None:
        code = "from time import sleep\nsleep(0.01)"
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertFalse(data["success"])

    async def test_time_tzset_is_blocked(self) -> None:
        # ``tzset`` is Unix-only on the real module; the shielded module must
        # never expose it on any platform. Probing via attribute access
        # raises AttributeError (no ``hasattr`` in sandbox builtins).
        code = "import time\ntime.tzset()"
        result = await self.tool.ainvoke({"code": code})
        data = json.loads(result)
        self.assertFalse(data["success"])
        self.assertIn("tzset", data["stderr"])


if __name__ == "__main__":
    unittest.main()
