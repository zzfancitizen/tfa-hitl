# Multi-Pod K8s Simulation (Local Testing)

Simulates a multi-pod K8s deployment locally to reproduce state-loss bugs
that occur when requests from the same conversation land on different pods.

## Quick Start

### 1. Start Backend Cluster (3 pods + load balancer)

```powershell
# From project root
.\test-k8s\start-cluster.ps1

# Custom: 5 pods starting at port 6001
.\test-k8s\start-cluster.ps1 -NumPods 5 -StartPort 6001
```

This starts:
- 3 A2A server instances on ports 5001, 5002, 5003
- 1 load balancer on port 5000 (randomly routes to pods)

Each pod writes logs to `test-k8s/logs/pod_N.log`.

### 2. Start Frontend

**Normal mode** (uses load balancer on port 5000, randomly hits different pods):
```powershell
cd frontend
npm run dev
```

**Multipod mode** (PodSwitcher UI lets you pick target pod manually):
```powershell
cd frontend
npm run dev:multipod
```

### 3. Stop Cluster

```powershell
.\test-k8s\stop-cluster.ps1

# Also clean log files
.\test-k8s\stop-cluster.ps1 -CleanLogs
```

## How It Works

```
Frontend (:3000)
    │
    ▼  Vite proxy → localhost:5000
Load Balancer (:5000)
    │  randomly picks a pod per request
    ├──► Pod 1 (:5001)  → logs/pod_1.log
    ├──► Pod 2 (:5002)  → logs/pod_2.log
    └──► Pod 3 (:5003)  → logs/pod_3.log
```

The load balancer does NOT use sticky sessions — each request may hit a
different pod, exactly like K8s service routing without session affinity.

## What Bugs This Exposes

| Symptom | Root Cause |
|---------|-----------|
| Conversation resets mid-chat | LangGraph `MemorySaver` is per-process |
| "Task not found" errors | `InMemoryTaskStore` is per-process |
| Business context lost | `CaseContextStore` is per-process |
| Duplicate request processing | `RequestDeduplicator` is per-process |
| SSE events missing | `ObserverBus` subscribers are per-process |

## Log Files

```
test-k8s/logs/
├── pod_1.log            # All output (stdout+stderr) from pod on port 5001
├── pod_2.log
├── pod_3.log
├── load-balancer.log    # Routing decisions: [LB] POST / contextId=abc -> :5002
└── cluster.pids         # PID tracking (auto-managed)
```

Tail logs live:
```powershell
Get-Content test-k8s\logs\pod_1.log -Wait -Tail 20
Get-Content test-k8s\logs\load-balancer.log -Wait -Tail 20
```

## Multipod Frontend Mode

When using `npm run dev:multipod`, a dropdown bar appears at the top of the UI:
- **Auto (LB :5000)** — routes through load balancer (random pod)
- **Pod 1 (:5001)** — sends directly to pod 1
- **Pod 2 (:5002)** — sends directly to pod 2
- **Pod 3 (:5003)** — sends directly to pod 3

Switch mid-conversation to reproduce the bug: start on Pod 1, then switch to
Pod 2 — Pod 2 has no memory of the conversation.

## Files

```
test-k8s/                          # Backend scripts (project root)
├── start-cluster.ps1              # Start N pods + load balancer
├── stop-cluster.ps1               # Stop all, verify ports released
├── load-balancer.py               # Random-routing reverse proxy
├── README.md                      # This file
└── logs/                          # Pod log output (gitignored)

frontend/test-k8s/                 # Frontend test overlay
├── vite.config.multipod.js        # Vite config with per-pod proxies
├── index.html                     # Multipod HTML entry
├── main.multipod.jsx              # Multipod React entry
├── App.multipod.jsx               # Wraps App with PodSwitcher
└── PodSwitcher.jsx                # UI dropdown to pick target pod
```

## Troubleshooting

| Problem | Fix |
|---------|-----|
| Port still in use after stop | `.\test-k8s\stop-cluster.ps1` (auto-kills orphans via netstat) |
| Logs are empty | Restart cluster — old processes may not have been cleaned |
| Frontend can't connect | Wait ~5s after start for pods to initialize |
| Load balancer errors | Pods not ready yet — transient, retries work |
