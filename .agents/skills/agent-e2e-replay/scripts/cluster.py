"""Cluster lifecycle for agent-e2e-replay.

Self-contained: shells out to support/start-cluster.ps1 and
support/stop-cluster.ps1 inside this SKILL folder. Reads cluster.pids
written by the SKILL's own start script — does NOT depend on
test-k8s/.
"""
from __future__ import annotations

import asyncio
import subprocess
import time
from pathlib import Path

import httpx

_SKILL_DIR = Path(__file__).resolve().parent.parent
_SUPPORT_DIR = _SKILL_DIR / "support"
_LOGS_DIR = _SKILL_DIR / "logs"
_PIDS_FILE = _LOGS_DIR / "cluster.pids"

_START_SCRIPT = _SUPPORT_DIR / "start-cluster.ps1"
_STOP_SCRIPT = _SUPPORT_DIR / "stop-cluster.ps1"


def parse_pids(text: str) -> list[tuple[int, str, int]]:
    """Parse cluster.pids lines (pid:name:port) into tuples.

    Returns list of (pid, name, port). Skips blank/garbage lines.
    """
    out: list[tuple[int, str, int]] = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        parts = stripped.split(":")
        if len(parts) != 3:
            continue
        try:
            pid = int(parts[0])
            port = int(parts[2])
        except ValueError:
            continue
        out.append((pid, parts[1], port))
    return out


def read_pids() -> list[tuple[int, str, int]]:
    if not _PIDS_FILE.exists():
        return []
    return parse_pids(_PIDS_FILE.read_text(encoding="utf-8"))


def pod_log_paths() -> list[Path]:
    """Discover pod log files from current cluster.pids state."""
    entries = read_pids()
    pod_names = sorted({name for _, name, _ in entries if name.startswith("pod_")})
    return [_LOGS_DIR / f"{name}.log" for name in pod_names]


def lb_url(load_balancer_port: int) -> str:
    return f"http://localhost:{load_balancer_port}"


def pod_urls(pod_start_port: int, num_pods: int) -> list[str]:
    return [f"http://localhost:{pod_start_port + i}" for i in range(num_pods)]


def _run_powershell(script: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    cmd = [
        "powershell.exe",
        "-NoProfile",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script),
        *args,
    ]
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def start_cluster(num_pods: int, pod_start_port: int, lb_port: int) -> str:
    """Invoke SKILL's start-cluster.ps1. Returns combined stdout+stderr."""
    _LOGS_DIR.mkdir(parents=True, exist_ok=True)
    args = [
        "-NumPods", str(num_pods),
        "-StartPort", str(pod_start_port),
        "-LoadBalancerPort", str(lb_port),
    ]
    proc = _run_powershell(_START_SCRIPT, args)
    return (proc.stdout or "") + (proc.stderr or "")


def stop_cluster() -> str:
    """Invoke SKILL's stop-cluster.ps1. Idempotent. Returns combined output."""
    if not _PIDS_FILE.exists():
        return "[INFO] no cluster.pids; nothing to stop\n"
    proc = _run_powershell(_STOP_SCRIPT, [])
    return (proc.stdout or "") + (proc.stderr or "")


async def _probe_url(url: str, timeout: float) -> bool:
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url)
        return resp.status_code == 200
    except Exception:
        return False


async def wait_until_ready(
    pod_urls_list: list[str], lb_url_str: str, timeout_s: int
) -> None:
    """Poll each pod's /.well-known/agent-card.json then the LB. Read-only (D15)."""
    deadline = time.monotonic() + timeout_s
    pending = list(pod_urls_list) + [lb_url_str]
    while pending and time.monotonic() < deadline:
        still_pending: list[str] = []
        for url in pending:
            ready = await _probe_url(f"{url}/.well-known/agent-card.json", 5.0)
            if not ready:
                still_pending.append(url)
        pending = still_pending
        if pending:
            await asyncio.sleep(1.0)
    if pending:
        raise RuntimeError(
            f"cluster readiness timeout after {timeout_s}s; "
            f"these endpoints never returned 200: {pending}"
        )
