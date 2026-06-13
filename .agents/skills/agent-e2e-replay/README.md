# agent-e2e-replay — operator guide

## Prerequisites

1. **Python env active** — same venv used to run the agent locally (the SKILL
   reuses the project's `app/main.py` to spawn pods).
2. **Free ports**: 5100, 5101, 5102. Conflict check:
   ```powershell
   netstat -ano | findstr ":510"
   ```
3. **Env file** — copy `.env.example` to `.env` in this SKILL folder and fill in
   the AGENT_MEMORY_* + AGENT_ID values, OR ensure they're already in
   `app/.env.local` (the runner falls back automatically).

## Quick start

```bash
# From project root
python .claude/skills/agent-e2e-replay/scripts/runner.py
```

The runner:
1. Runs `--self-test` internally (data-only checks; aborts on fail).
2. Loads env via `env_loader.py`, fails fast if any required key is missing.
3. Spawns 2 pods + LB via `support/start-cluster.ps1`.
4. Polls each pod's `/.well-known/agent-card.json` until 200 (read-only D15).
5. Drives the YAML scenario turn by turn, **stop-on-first-failure (D11)**.
6. Sleeps 5s for flush settle, reads chat_history via `memory_client.py`.
7. Runs all assertions across **all running pod logs** (merged regex counts).
8. Writes `out/<scenario>-<run_id>.json` and prints a PASS/FAIL summary.
9. **Always** stops the cluster in `finally:` — no leaked pods on Ctrl+C.

## Adding a new scenario

1. Drop a new YAML in `scenarios/`. Mirror `dispatch-chat-history-5turn.yaml`.
2. List the env keys your scenario needs in `env_required:`.
3. Set `cluster.num_pods` (≥2 recommended for cross-pod assertions).
4. Use `${RUN_ID}` placeholder in `context.thread_id_prefix` and
   `output.path` for unique file naming.
5. For log-level assertions, reference the prefix as `${thread_id_prefix}`
   inside the regex pattern.
6. Run via `--scenario <path>`.

## Output JSON shape

```json
{
  "started_at": "2026-06-01T14:30:00+00:00",
  "context_id": "e2e-replay-1a2b3c4d",
  "pod_url": "http://localhost:5100",
  "log_files": [".../pod_1.log", ".../pod_2.log"],
  "pod_logs":  [".../pod_1.log", ".../pod_2.log"],
  "turns_completed": 5,
  "transcript": [
    {"turn_id": "T1", "agent_text": "...", "elapsed_sec": 1.2, ...},
    ...
  ],
  "assertions": [
    {"name": "regex_count_at_least::...", "passed": true, "detail": {...}},
    ...
  ],
  "all_passed": true,
  "aborted_at_turn": null,
  "abort_reason": null
}
```

## Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| `missing required env keys` | `.env` absent and `app/.env.local` missing keys | copy `.env.example` to `.env`, fill in values |
| `cluster readiness timeout` | pod failed to bind in time | check `logs/pod_*.log` for stack trace |
| `cross_pod_handoff_observed FAIL` | LB sent every turn to one pod | check `support/load-balancer.py` round-robin policy or just retry |
| ports in use | prior cluster left running | `powershell.exe -File support/stop-cluster.ps1` |
| `parse_pids` returns empty | start-cluster failed to write `cluster.pids` | inspect `logs/load-balancer.log` |

## Self-test (no cluster)

```bash
python .claude/skills/agent-e2e-replay/scripts/runner.py --self-test
```

Validates: schema/YAML parsing, `parse_pids`, basic assertion shape. Used as
a precondition inside every full run.

## Regression-proof workflow

To verify a bug fix is real:

1. With fix in place: run skill — expect green.
2. Locally `git revert <fix-commit>` (do not push) — re-run skill.
3. Expect the corresponding assertion to FAIL with a clear `pattern` /
   `count` / `min` / `max` detail block.
4. `git revert <revert-commit>` to restore — re-run, expect green.

If step 2 still passes green, the harness is missing an invariant.
Add or tighten an assertion in the relevant scenario.
