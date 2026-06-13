"""Frozen dataclasses + YAML loader for agent-e2e-replay scenarios.

Pure data shapes — no I/O outside of `load_scenario`. Functions <20 lines.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class ClusterSpec:
    num_pods: int
    pod_start_port: int
    load_balancer_port: int
    startup_timeout_s: int


@dataclass(frozen=True)
class Turn:
    id: str
    user_text: str
    expect_reply_includes: tuple[str, ...] = ()
    expect_reply_excludes: tuple[str, ...] = ()


@dataclass(frozen=True)
class AssertionSpec:
    kind: str
    params: tuple[tuple[str, Any], ...]

    def get(self, key: str, default: Any = None) -> Any:
        for k, v in self.params:
            if k == key:
                return v
        return default


@dataclass(frozen=True)
class Scenario:
    name: str
    description: str
    cluster: ClusterSpec
    env_required: tuple[str, ...]
    thread_id_prefix_template: str
    turns: tuple[Turn, ...]
    assertions: tuple[AssertionSpec, ...]
    output_path_template: str


@dataclass(frozen=True)
class TurnResult:
    turn_id: str
    user_text: str
    agent_text: str
    elapsed_sec: float
    response_kind: str
    response_state: str
    error: str = ""


@dataclass(frozen=True)
class AssertionResult:
    name: str
    passed: bool
    detail: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RunResult:
    started_at: str
    context_id: str
    pod_url: str
    log_files: tuple[str, ...]
    pod_logs: tuple[str, ...]
    turns_completed: int
    transcript: tuple[TurnResult, ...]
    assertions: tuple[AssertionResult, ...]
    all_passed: bool
    aborted_at_turn: int | None
    abort_reason: str | None


def _to_assertion_spec(raw: Any) -> AssertionSpec:
    if isinstance(raw, str):
        return AssertionSpec(kind=raw, params=())
    if not isinstance(raw, dict) or "kind" not in raw:
        raise ValueError(f"assertion entry must be str or dict with 'kind': {raw!r}")
    kind = raw["kind"]
    params = tuple((k, v) for k, v in raw.items() if k != "kind")
    return AssertionSpec(kind=kind, params=params)


def _flatten_assertions(raw_blocks: dict[str, Any]) -> tuple[AssertionSpec, ...]:
    out: list[AssertionSpec] = []
    for block_name in ("protocol", "logs", "memory", "infra"):
        for entry in raw_blocks.get(block_name, []) or []:
            out.append(_to_assertion_spec(entry))
    return tuple(out)


def _to_turn(raw: dict[str, Any]) -> Turn:
    return Turn(
        id=str(raw["id"]),
        user_text=str(raw["user_text"]),
        expect_reply_includes=tuple(raw.get("expect_reply_includes") or ()),
        expect_reply_excludes=tuple(raw.get("expect_reply_excludes") or ()),
    )


def _to_cluster(raw: dict[str, Any]) -> ClusterSpec:
    return ClusterSpec(
        num_pods=int(raw["num_pods"]),
        pod_start_port=int(raw["pod_start_port"]),
        load_balancer_port=int(raw["load_balancer_port"]),
        startup_timeout_s=int(raw["startup_timeout_s"]),
    )


def load_scenario(path: Path) -> Scenario:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return Scenario(
        name=str(raw["name"]),
        description=str(raw.get("description", "")),
        cluster=_to_cluster(raw["cluster"]),
        env_required=tuple(raw.get("env_required") or ()),
        thread_id_prefix_template=str(raw["context"]["thread_id_prefix"]),
        turns=tuple(_to_turn(t) for t in raw["turns"]),
        assertions=_flatten_assertions(raw.get("assertions", {})),
        output_path_template=str(raw["output"]["path"]),
    )
