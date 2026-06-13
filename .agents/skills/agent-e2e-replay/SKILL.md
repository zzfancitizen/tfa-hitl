---
name: agent-e2e-replay
description: Run an automated multi-turn end-to-end regression of the Treasury Transaction Agent against a self-spawned 2-pod cluster. Use when you want full regression coverage after any code change without manual cluster lifecycle / log grepping. Triggers include "agent-e2e-replay", "e2e replay", "run the e2e harness", "run the regression", "e2e regression test", or "verify J3-style multi-turn" or after fixing any bug touching supervisor / chat_history / sandbox / cross-pod.
---

# agent-e2e-replay — automated multi-turn e2e regression

## What this skill does

One command (`python .Codex/skills/agent-e2e-replay/scripts/runner.py`)
spawns a 2-pod cluster on isolated ports (5100/5101/5102), drives a
multi-turn YAML scenario against it, and verifies invariants over the
**merged** pod logs + Agent Memory chat history. Replaces all prior
manual rituals (`start-cluster.ps1` → curl → grep → eyeball T3 reply).

The whole skill is self-contained inside `.Codex/skills/agent-e2e-replay/`
— it never imports from `app/`, never touches `test-k8s/*`, never
modifies any agent-card endpoint. Per plan §D5/D7-D9.

## When to use

- After any code change touching supervisor, dispatch, chat_history persistence, sandbox, or cluster bootstrap
- Before pushing a feature branch
- Whenever a future bug looks similar to Bug #9 / #11 / #12 / #13 (see traceability section)
- When you want to **regression-prove** a bug fix by reverting the fix locally and watching the harness go RED

## How to invoke

```bash
# Default scenario (covers Bug #9/#11/#12/#13 in one run)
python .Codex/skills/agent-e2e-replay/scripts/runner.py

# Self-test only (no cluster, no LLM, validates skill internals)
python .Codex/skills/agent-e2e-replay/scripts/runner.py --self-test

# Custom scenario
python .Codex/skills/agent-e2e-replay/scripts/runner.py \
  --scenario .Codex/skills/agent-e2e-replay/scenarios/<name>.yaml
```

Output JSON: `.Codex/skills/agent-e2e-replay/out/<scenario>-<run_id>.json` (gitignored).
Pod logs: `.Codex/skills/agent-e2e-replay/logs/pod_*.log` (gitignored).

Stop a stuck cluster: `powershell.exe -File .Codex/skills/agent-e2e-replay/support/stop-cluster.ps1`.

## Scenarios

| File | Covers | Notes |
| --- | --- | --- |
| `scenarios/dispatch-chat-history-5turn.yaml` | Bug #9 / #11 / #12 / #13 | Default; 2-pod cluster, 5 turns |

Add new scenarios by writing another YAML in `scenarios/` — the runner is data-driven, no code changes needed.

## v1 invariant catalog (frozen)

The runner currently understands these assertion `kind`s. Listed
together so a scenario author can pick the right primitive without
opening the source.

**Protocol** (every turn, implicit unless suppressed):
- `http_200_per_turn`
- `task_status_completed_per_turn`
- `context_id_echoed_all_turns`

**Log-level** (regex over MERGED pod logs from all running pods):
- `regex_count_at_least` { pattern, min }
- `regex_count_at_most` { pattern, max }
- `cross_pod_handoff_observed` { thread_id_var, min_pods }
- `must_not_contain_any` { where: pod_logs, patterns: [...] }

**Agent-Memory** (via OData `chatHistory?$orderby=createdAt asc`):
- `createdAt_monotonic_strict`
- `no_duplicate_message_ids`

**Reply-text** (per-turn, configured via `expect_reply_excludes` on each Turn):
- substring match, case-insensitive

**Infrastructure**:
- `pod_count_unchanged`

## Bug → invariant traceability

This is the contract: every shipped bug has at least one assertion in
the v1 catalog that goes RED if the fix is reverted. If you ship a
new bug class, add a scenario AND extend this table.

| Bug | Class | Caught by | Pattern / detail |
| --- | --- | --- | --- |
| **#9** sandbox `time` module shadowing | log-level | `regex_count_at_most` | `Module 'time' is not available` max=0 |
| **#9** (defense-in-depth) | reply-text | `expect_reply_excludes` | per-turn `Traceback` exclusion catches leaked sandbox errors |
| **#11** supervisor flush silent loss | log-level | `regex_count_at_least` | `hybrid_checkpointer\.flushed thread_id=${thread_id_prefix}` min=#turns |
| **#12** same-`createdAt` batched write | log-level | `regex_count_at_most` | `'createdCount': [2-9]` max=0 (proves split-batch fix held) |
| **#12** read-side ordering | agent-memory | `createdAt_monotonic_strict` | strict ascending across all messages of session |
| **#13** cross-turn flush via `aput`-then-`aget_tuple` | log-level | `regex_count_at_least` | same flush-count primitive as Bug #11 (5 turns → ≥5 flushes) |
| **#13** prod-realism cross-pod | log-level | `cross_pod_handoff_observed` | thread_id appears in ≥2 distinct pod logs |
| (general regression) | log-level | `regex_count_at_most` | `hybrid_checkpointer\.flush_failed` max=0 |
| (general safety) | log-level | `regex_count_at_most` | `Traceback` max=0 |
| (general infra) | infra | `must_not_contain_any` | `OOMKilled`, `panic`, `CRITICAL` over pod_logs |

Bug #11 and Bug #13 share the same primary assertion (`flushed`
count ≥ #turns) — by design. Bug #11 was the same-pod intra-turn
silent loss; Bug #13 was the cross-turn `aput`-precedes-`aget_tuple`
silent loss. Both manifest as fewer-than-expected flush log lines, so
the same `regex_count_at_least` catches both. The `cross_pod_handoff_observed`
primitive is the **prod-realism layer** that proves the harness
actually exercised the LB's round-robin (i.e. the bug surface where
Bug #13 originally landed in production).

## Known fragilities (per plan §D5)

This SKILL is **read-only against production**. It never patches
`app/`, `tests/`, `test-k8s/`, or agent-card definitions. The
trade-off — read these before adding a new scenario:

1. **Log-key strings are hard-coded in scenario YAMLs.** Patterns like
   `hybrid_checkpointer\.flushed`, `'createdCount': [2-9]`, and
   `Module 'time' is not available` come from
   `app/plugins/agent_memory/hybrid_checkpointer.py` and the sandbox.
   If production renames a `logger.info(...)` key, every scenario
   regex silently stops matching and the harness goes green when it
   shouldn't. **Watch for this when refactoring loggers.** Mitigation:
   the failure detail prints `pattern` + `count` + `min`/`max`, so a
   smoke run will at least show "regex matched 0 lines" loud and clear
   — but **only if** that scenario actually has a `_at_least`
   assertion guarding the log key.

2. **Triplet drift.** The `(agent_id, invoker_id, scoped_id)` triplet
   used to look up Agent Memory sessions is sourced from
   `app/.env.local` (read-only fallback) or the SKILL's own `.env`. If
   the pod's defaults drift, update the SKILL's `.env` to match. The
   runner fails fast with a `missing required env keys [...]` error —
   never silently runs against the wrong session.

3. **Sticky load-balancer would mute `cross_pod_handoff_observed`.** If
   `support/load-balancer.py` ever switches from round-robin to sticky
   sessions, the cross-pod assertion will FAIL on a clean run. That's
   correct behavior (it's reporting prod-realism is missing), but
   troubleshooting requires reading the LB code, not the assertion
   detail.

4. **No production code constants exported.** Per plan §D5 we did NOT
   add `LOG_KEY_FLUSHED = 'hybrid_checkpointer.flushed'` style
   constants in production. The local-only nature of this SKILL is
   the explicit trade-off. If this fragility ever bites in practice,
   the proper fix is a SEPARATE production-side commit — not a patch
   inside this SKILL.

## Drift watch

This SKILL ships its own copies of `start-cluster.ps1`,
`stop-cluster.ps1`, and `load-balancer.py` under `support/`. They were
forked from `test-k8s/` on 2026-06-01 (commits `f1a4ba4`/`fc83eb9` on
branch `feat/mcp-first-class-tools`). If `test-k8s/` gains useful
improvements later, audit and port them by hand — they will not
auto-sync. The independence is intentional (plan §D7) so this SKILL
cannot break production cluster scripts and vice versa.

Watch list of production files this SKILL is sensitive to:
- `app/plugins/agent_memory/hybrid_checkpointer.py` (log keys)
- `app/plugins/agent_memory/client.py` (Agent Memory OData paths)
- `app/main.py` (port + agent-card endpoint shape)
- `app/.env.local` (env triplet defaults)

If any of those change shape, run `--self-test` first (catches data-shape
breakage without firing up a cluster), then re-run a full scenario.

## Out of scope (won't catch these)

- Cross-pod multi-region scenarios
- Session-TTL boundary scenarios (1h+ idle reload)
- LangGraph `aput`-then-`aget_tuple` ordering at turn boundary (Bug #13's
  exact mechanism — needs production debug logs to detect; current
  scenario only catches the **outcome**, not the **ordering event**)
- Indexical-reference correctness ("use the second one" semantics)
- Concurrent same-thread requests
- CI integration (manual invocation only in v1)
- Production code constants for log keys (D5 trade-off)
- Adding new pytest tests (D5/D14 — `--self-test` is the only verification mode)

## Adding a new scenario

1. Copy `scenarios/dispatch-chat-history-5turn.yaml` to a new file.
2. Update `name`, `description`, `cluster.num_pods`, `turns`.
3. List required env keys in `env_required:` (runner fails fast if missing).
4. Reference `${RUN_ID}` in `context.thread_id_prefix` for unique runs.
5. Reference `${thread_id_prefix}` in log regex patterns to scope to this run.
6. Run via `--scenario <path>`.
7. **Verify regression-proof:** revert a known-good fix, expect RED.
   If it stays green, your assertions are too loose — tighten before
   merging the scenario.
