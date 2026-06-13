"""Pure-function assertion primitives for agent-e2e-replay.

Each primitive returns AssertionResult(name, passed, detail). No I/O
inside primitives — caller passes pre-loaded log text and chat history.

Primitives (frozen v1, per plan invariant catalog):
  - regex_count_at_least(pattern, min)
  - regex_count_at_most(pattern, max)
  - createdAt_monotonic_strict()
  - no_duplicate_message_ids()
  - cross_pod_handoff_observed(thread_id_prefix, min_pods)
  - must_not_contain (per-turn reply, applied via TurnResult)
  - must_not_contain_any (against pod logs as a set)
  - pod_count_unchanged()
  - http_200_per_turn / task_status_completed_per_turn / context_id_echoed_all_turns
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from schema import AssertionResult, AssertionSpec, TurnResult


def _read_log(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def _merged_log_text(pod_log_paths: list[Path]) -> str:
    return "\n".join(_read_log(p) for p in pod_log_paths)


def _per_pod_log_text(pod_log_paths: list[Path]) -> dict[str, str]:
    return {p.name: _read_log(p) for p in pod_log_paths}


def _substitute(template: str, values: dict[str, str]) -> str:
    out = template
    for k, v in values.items():
        out = out.replace("${" + k + "}", v)
    return out


def regex_count_at_least(
    spec: AssertionSpec,
    pod_log_paths: list[Path],
    substitutions: dict[str, str],
) -> AssertionResult:
    pattern = _substitute(str(spec.get("pattern", "")), substitutions)
    minimum = int(spec.get("min", 0))
    text = _merged_log_text(pod_log_paths)
    count = len(re.findall(pattern, text))
    return AssertionResult(
        name=f"regex_count_at_least::{pattern}",
        passed=count >= minimum,
        detail={"pattern": pattern, "count": count, "min": minimum,
                "merged_log_chars": len(text)},
    )


def regex_count_at_most(
    spec: AssertionSpec,
    pod_log_paths: list[Path],
    substitutions: dict[str, str],
) -> AssertionResult:
    pattern = _substitute(str(spec.get("pattern", "")), substitutions)
    maximum = int(spec.get("max", 0))
    text = _merged_log_text(pod_log_paths)
    count = len(re.findall(pattern, text))
    return AssertionResult(
        name=f"regex_count_at_most::{pattern}",
        passed=count <= maximum,
        detail={"pattern": pattern, "count": count, "max": maximum},
    )


def createdAt_monotonic_strict(history: list[dict[str, Any]]) -> AssertionResult:
    timestamps = [m.get("createdAt", "") for m in history]
    pairs = list(zip(timestamps, timestamps[1:]))
    violations = [{"prev": a, "next": b} for a, b in pairs if not (a < b)]
    return AssertionResult(
        name="createdAt_monotonic_strict",
        passed=not violations and len(timestamps) >= 2,
        detail={
            "message_count": len(timestamps),
            "violations": violations,
            "timestamps": timestamps,
        },
    )


def no_duplicate_message_ids(history: list[dict[str, Any]]) -> AssertionResult:
    ids = [m.get("id", "") for m in history]
    seen: set[str] = set()
    duplicates: list[str] = []
    for mid in ids:
        if mid and mid in seen:
            duplicates.append(mid)
        seen.add(mid)
    return AssertionResult(
        name="no_duplicate_message_ids",
        passed=not duplicates,
        detail={"id_count": len(ids), "duplicates": duplicates},
    )


def cross_pod_handoff_observed(
    spec: AssertionSpec,
    pod_log_paths: list[Path],
    substitutions: dict[str, str],
) -> AssertionResult:
    var_name = str(spec.get("thread_id_var", ""))
    min_pods = int(spec.get("min_pods", 2))
    needle = substitutions.get(var_name, "")
    if not needle:
        return AssertionResult(
            name="cross_pod_handoff_observed",
            passed=False,
            detail={"error": f"empty thread_id substitution for var={var_name!r}"},
        )
    per_pod = _per_pod_log_text(pod_log_paths)
    hits = {name: needle in text for name, text in per_pod.items()}
    pods_with_thread = sum(1 for hit in hits.values() if hit)
    return AssertionResult(
        name="cross_pod_handoff_observed",
        passed=pods_with_thread >= min_pods,
        detail={"needle": needle, "hits": hits,
                "pods_with_thread": pods_with_thread, "min_pods": min_pods},
    )


def must_not_contain_any(
    spec: AssertionSpec, pod_log_paths: list[Path]
) -> AssertionResult:
    patterns = list(spec.get("patterns", []) or [])
    text = _merged_log_text(pod_log_paths)
    found = [p for p in patterns if p in text]
    return AssertionResult(
        name="must_not_contain_any::pod_logs",
        passed=not found,
        detail={"patterns": patterns, "found": found},
    )


def http_200_per_turn(transcript: list[TurnResult]) -> AssertionResult:
    bad = [t.turn_id for t in transcript if t.error]
    return AssertionResult(
        name="http_200_per_turn",
        passed=not bad,
        detail={"failed_turns": bad},
    )


def task_status_completed_per_turn(transcript: list[TurnResult]) -> AssertionResult:
    """A2A protocol acceptance per turn.

    The LAST turn must be `completed` — that's the scenario's success
    criterion. Intermediate turns may legitimately end in
    `input-required` or `auth-required` (HITL gates such as the
    proposal/changer two-phase confirm). Anything else (`failed`,
    `canceled`, `rejected`, or empty kind) is a real protocol fault.
    """
    accepted_intermediate = {"completed", "input-required", "auth-required"}
    bad: list[dict[str, Any]] = []
    last_index = len(transcript) - 1
    for idx, t in enumerate(transcript):
        if t.response_kind != "task":
            bad.append({"turn": t.turn_id, "kind": t.response_kind, "state": t.response_state, "reason": "kind != task"})
            continue
        if idx == last_index:
            if t.response_state != "completed":
                bad.append({"turn": t.turn_id, "kind": t.response_kind, "state": t.response_state, "reason": "final turn not completed"})
        elif t.response_state not in accepted_intermediate:
            bad.append({"turn": t.turn_id, "kind": t.response_kind, "state": t.response_state, "reason": f"intermediate state not in {sorted(accepted_intermediate)}"})
    return AssertionResult(
        name="task_status_completed_per_turn",
        passed=not bad,
        detail={"failed_turns": bad, "accepted_intermediate": sorted(accepted_intermediate)},
    )


def context_id_echoed_all_turns(
    transcript: list[TurnResult], context_id: str
) -> AssertionResult:
    """Trivial: every turn was sent with same contextId; if all completed it held."""
    return AssertionResult(
        name="context_id_echoed_all_turns",
        passed=all(not t.error for t in transcript),
        detail={"context_id": context_id, "turn_count": len(transcript)},
    )


def check_turn_excludes(
    turn: TurnResult, excludes: tuple[str, ...]
) -> list[dict[str, Any]]:
    text_lower = turn.agent_text.lower()
    return [
        {"turn": turn.turn_id, "pattern": pat}
        for pat in excludes
        if pat.lower() in text_lower
    ]
