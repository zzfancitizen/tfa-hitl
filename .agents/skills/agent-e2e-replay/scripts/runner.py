"""agent-e2e-replay runner — orchestrate cluster, drive scenario, emit JSON.

Per plan D11: stop-on-first-failure. Per D14: built-in --self-test.
Per D10: output JSON includes started_at, context_id, pod_url, log_files,
pod_logs, turns_completed, transcript, assertions, all_passed,
aborted_at_turn, abort_reason.
"""
from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Local imports — same folder, plain modules.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import assertions  # noqa: E402
import cluster  # noqa: E402
import env_loader  # noqa: E402
from memory_client import MemoryReader  # noqa: E402
from schema import (  # noqa: E402
    AssertionResult,
    Scenario,
    TurnResult,
    load_scenario,
)

import httpx  # noqa: E402


_SKILL_DIR = Path(__file__).resolve().parent.parent
_DEFAULT_SCENARIO = _SKILL_DIR / "scenarios" / "dispatch-chat-history-5turn.yaml"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _reconfigure_stdout() -> None:
    """D11: UTF-8 stdout/stderr to prevent cp1252 emoji crash on Windows."""
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def _print_assertion(res: AssertionResult) -> None:
    status = "PASS" if res.passed else "FAIL"
    print(f"  [{status}] {res.name}")
    for k, v in res.detail.items():
        v_str = str(v)
        if len(v_str) > 200:
            v_str = v_str[:200] + " ..."
        print(f"      {k}: {v_str}")


def _build_jsonrpc(context_id: str, user_text: str) -> dict[str, Any]:
    return {
        "jsonrpc": "2.0",
        "id": str(uuid.uuid4()),
        "method": "message/send",
        "params": {
            "message": {
                "messageId": str(uuid.uuid4()),
                "role": "user",
                "parts": [{"kind": "text", "text": user_text}],
                "contextId": context_id,
            },
        },
    }


def _extract_agent_text(rpc_response: dict[str, Any]) -> str:
    result = rpc_response.get("result", {})
    artifacts = result.get("artifacts", [])
    if not artifacts:
        return ""
    parts = artifacts[0].get("parts", [])
    if not parts:
        return ""
    return parts[0].get("text", "")


async def _send_turn(
    http_client: httpx.AsyncClient,
    lb_url: str,
    context_id: str,
    user_text: str,
    timeout_s: float,
) -> tuple[dict[str, Any], float]:
    body = _build_jsonrpc(context_id, user_text)
    started = time.monotonic()
    resp = await http_client.post(lb_url + "/", json=body, timeout=timeout_s)
    elapsed = time.monotonic() - started
    resp.raise_for_status()
    return resp.json(), elapsed


def _to_turn_result(
    turn_id: str, user_text: str, rpc: dict[str, Any], elapsed: float
) -> TurnResult:
    result = rpc.get("result", {}) if rpc else {}
    return TurnResult(
        turn_id=turn_id,
        user_text=user_text,
        agent_text=_extract_agent_text(rpc),
        elapsed_sec=round(elapsed, 2),
        response_kind=str(result.get("kind", "")),
        response_state=str(result.get("status", {}).get("state", "")),
        error="",
    )


def _failed_turn(turn_id: str, user_text: str, err: Exception) -> TurnResult:
    return TurnResult(
        turn_id=turn_id, user_text=user_text, agent_text="",
        elapsed_sec=0.0, response_kind="", response_state="",
        error=f"{type(err).__name__}: {err}",
    )


async def _drive_turns(
    scenario: Scenario, context_id: str
) -> tuple[list[TurnResult], int | None, str | None]:
    """Drive each turn in order; abort at first failure (D11)."""
    transcript: list[TurnResult] = []
    lb = cluster.lb_url(scenario.cluster.load_balancer_port)
    async with httpx.AsyncClient(timeout=300.0) as h:
        for idx, turn in enumerate(scenario.turns, start=1):
            print(f"\n  T{idx} {turn.id}: {turn.user_text!r}")
            try:
                rpc, elapsed = await _send_turn(h, lb, context_id, turn.user_text, 240.0)
            except Exception as e:
                print(f"  T{idx} HTTP FAIL: {e}")
                transcript.append(_failed_turn(turn.id, turn.user_text, e))
                return transcript, idx, f"HTTP failure on turn {turn.id}: {e}"
            tr = _to_turn_result(turn.id, turn.user_text, rpc, elapsed)
            print(f"    elapsed={tr.elapsed_sec}s reply={tr.agent_text[:120]!r}")
            transcript.append(tr)
            violations = assertions.check_turn_excludes(tr, turn.expect_reply_excludes)
            if violations:
                return transcript, idx, f"reply contained excluded pattern(s): {violations}"
    return transcript, None, None


def _dispatch_log_assertion(
    spec: Any, pod_log_paths: list[Path], substitutions: dict[str, str]
) -> AssertionResult | None:
    if spec.kind == "regex_count_at_least":
        return assertions.regex_count_at_least(spec, pod_log_paths, substitutions)
    if spec.kind == "regex_count_at_most":
        return assertions.regex_count_at_most(spec, pod_log_paths, substitutions)
    if spec.kind == "cross_pod_handoff_observed":
        return assertions.cross_pod_handoff_observed(spec, pod_log_paths, substitutions)
    if spec.kind == "must_not_contain_any":
        return assertions.must_not_contain_any(spec, pod_log_paths)
    return None


def _dispatch_protocol_assertion(
    kind: str, transcript: list[TurnResult], context_id: str
) -> AssertionResult | None:
    if kind == "http_200_per_turn":
        return assertions.http_200_per_turn(transcript)
    if kind == "task_status_completed_per_turn":
        return assertions.task_status_completed_per_turn(transcript)
    if kind == "context_id_echoed_all_turns":
        return assertions.context_id_echoed_all_turns(transcript, context_id)
    return None


def _dispatch_memory_assertion(
    kind: str, history: list[dict[str, Any]]
) -> AssertionResult | None:
    if kind == "createdAt_monotonic_strict":
        return assertions.createdAt_monotonic_strict(history)
    if kind == "no_duplicate_message_ids":
        return assertions.no_duplicate_message_ids(history)
    return None


def _evaluate_assertions(
    scenario: Scenario,
    transcript: list[TurnResult],
    context_id: str,
    pod_log_paths: list[Path],
    history: list[dict[str, Any]],
    substitutions: dict[str, str],
) -> list[AssertionResult]:
    out: list[AssertionResult] = []
    for spec in scenario.assertions:
        log_res = _dispatch_log_assertion(spec, pod_log_paths, substitutions)
        if log_res is not None:
            out.append(log_res); continue
        proto_res = _dispatch_protocol_assertion(spec.kind, transcript, context_id)
        if proto_res is not None:
            out.append(proto_res); continue
        mem_res = _dispatch_memory_assertion(spec.kind, history)
        if mem_res is not None:
            out.append(mem_res); continue
        if spec.kind == "pod_count_unchanged":
            out.append(AssertionResult(
                name="pod_count_unchanged",
                passed=len(pod_log_paths) == scenario.cluster.num_pods,
                detail={"expected": scenario.cluster.num_pods, "found": len(pod_log_paths)},
            )); continue
        out.append(AssertionResult(
            name=f"unknown::{spec.kind}", passed=False,
            detail={"reason": f"no dispatcher for kind={spec.kind!r}"},
        ))
    return out


async def _read_history(
    env: dict[str, str], context_id: str
) -> list[dict[str, Any]]:
    reader = MemoryReader(
        base_url=env["AGENT_MEMORY_BASE_URL"],
        token_url=env["AGENT_MEMORY_TOKEN_URL"],
        client_id=env["AGENT_MEMORY_CLIENT_ID"],
        client_secret=env["AGENT_MEMORY_CLIENT_SECRET"],
    )
    sid = await reader.find_session_id(context_id, env["AGENT_ID"])
    if not sid:
        return []
    return await reader.get_chat_history(sid, limit=200)


def _serialize(run: Any) -> Any:
    if dataclasses.is_dataclass(run):
        return {k: _serialize(v) for k, v in dataclasses.asdict(run).items()}
    if isinstance(run, (list, tuple)):
        return [_serialize(x) for x in run]
    if isinstance(run, dict):
        return {k: _serialize(v) for k, v in run.items()}
    return run


def _resolve_output_path(template: str, name: str, run_id: str) -> Path:
    rendered = template.replace("${name}", name).replace("${RUN_ID}", run_id)
    return Path(rendered) if Path(rendered).is_absolute() else _SKILL_DIR.parent.parent.parent / rendered


def self_test() -> int:
    """D14: pure-data self-test, no cluster, no network."""
    _reconfigure_stdout()
    print("=== agent-e2e-replay --self-test ===")
    failures: list[str] = []
    pids = cluster.parse_pids("12345:python:5101\n12346:python:5102\n0:lb:5100\n")
    if pids != [(12345, "python", 5101), (12346, "python", 5102), (0, "lb", 5100)]:
        failures.append(f"parse_pids unexpected: {pids}")
    if not _DEFAULT_SCENARIO.exists():
        failures.append(f"default scenario missing: {_DEFAULT_SCENARIO}")
    else:
        scen = load_scenario(_DEFAULT_SCENARIO)
        if scen.cluster.num_pods != 2:
            failures.append(f"default scenario num_pods != 2: {scen.cluster.num_pods}")
        if not scen.turns:
            failures.append("default scenario has no turns")
    fake_history = [{"createdAt": "2026-01-01T00:00:01Z", "id": "a"},
                    {"createdAt": "2026-01-01T00:00:02Z", "id": "b"}]
    res = assertions.createdAt_monotonic_strict(fake_history)
    if not res.passed:
        failures.append(f"createdAt_monotonic_strict on ascending input failed: {res}")
    for f in failures:
        print(f"  FAIL {f}")
    if failures:
        print("self_test: FAIL"); return 1
    print("self_test: PASS"); return 0


async def run_scenario(scenario_path: Path) -> int:
    _reconfigure_stdout()
    if self_test() != 0:
        print("aborting: self-test failed before cluster start")
        return 2
    scenario = load_scenario(scenario_path)
    print(f"=== agent-e2e-replay {scenario.name} {_now_iso()} ===")
    env = env_loader.load_env(scenario.env_required)
    env_loader.apply_to_environ(env)
    run_id = uuid.uuid4().hex[:8]
    context_id = scenario.thread_id_prefix_template.replace("${RUN_ID}", run_id)
    print(f"  context_id={context_id}")
    print(f"  starting cluster ({scenario.cluster.num_pods} pods)...")
    started_at = _now_iso()
    cluster.start_cluster(
        scenario.cluster.num_pods, scenario.cluster.pod_start_port,
        scenario.cluster.load_balancer_port,
    )
    try:
        await cluster.wait_until_ready(
            cluster.pod_urls(scenario.cluster.pod_start_port, scenario.cluster.num_pods),
            cluster.lb_url(scenario.cluster.load_balancer_port),
            scenario.cluster.startup_timeout_s,
        )
        transcript, aborted_at, abort_reason = await _drive_turns(scenario, context_id)
        print("\n  waiting 5s for flush settle...")
        await asyncio.sleep(5)
        history = await _read_history(env, context_id)
        pod_logs = cluster.pod_log_paths()
        results = _evaluate_assertions(
            scenario, transcript, context_id, pod_logs, history,
            substitutions={"thread_id_prefix": context_id},
        )
        all_passed = abort_reason is None and all(r.passed for r in results)
        print("\n=== Assertions ===")
        for r in results:
            _print_assertion(r)
        out_path = _resolve_output_path(scenario.output_path_template, scenario.name, run_id)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "started_at": started_at, "context_id": context_id,
            "pod_url": cluster.lb_url(scenario.cluster.load_balancer_port),
            "log_files": [str(p) for p in pod_logs],
            "pod_logs": [str(p) for p in pod_logs],
            "turns_completed": len(transcript),
            "transcript": [_serialize(t) for t in transcript],
            "assertions": [_serialize(r) for r in results],
            "all_passed": all_passed,
            "aborted_at_turn": aborted_at,
            "abort_reason": abort_reason,
        }
        out_path.write_text(json.dumps(payload, indent=2, default=str))
        print(f"\n  output -> {out_path}")
        print(f"\n=== {'PASS' if all_passed else 'FAIL'} ===")
        return 0 if all_passed else 1
    finally:
        print("\n  stopping cluster...")
        cluster.stop_cluster()


def main() -> int:
    parser = argparse.ArgumentParser(prog="agent-e2e-replay")
    parser.add_argument("--scenario", type=str, default=str(_DEFAULT_SCENARIO))
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    return asyncio.run(run_scenario(Path(args.scenario)))


if __name__ == "__main__":
    sys.exit(main())
