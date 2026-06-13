<#
.SYNOPSIS
    Start agent-e2e-replay's own multi-pod cluster (independent copy, D7).

.DESCRIPTION
    Self-contained launcher for the agent-e2e-replay SKILL. Spawns N
    backend pods on consecutive ports starting at -StartPort, plus this
    SKILL's own load-balancer.py on -LoadBalancerPort. Writes
    cluster.pids inside the SKILL's logs/ folder.

    Mirrors the test-k8s/ launcher logic but is independent — see
    plan §D7 for self-containment rationale. Runs from project root
    via PROJECT_ROOT discovery.

.PARAMETER NumPods
    Number of pods to start. Default: 2.

.PARAMETER StartPort
    First pod port. Default: 5101 (offset from test-k8s/ to avoid collision).

.PARAMETER LoadBalancerPort
    LB port. Default: 5100.
#>

param(
    [int]$NumPods = 2,
    [int]$StartPort = 5101,
    [int]$LoadBalancerPort = 5100
)

$SkillDir = Split-Path -Parent $PSScriptRoot
$ProjectRoot = (Resolve-Path (Join-Path $SkillDir "..\..\..")).Path
$LogDir = Join-Path $SkillDir "logs"
$PidFile = Join-Path $LogDir "cluster.pids"
$LbScript = Join-Path $PSScriptRoot "load-balancer.py"

if (-not (Test-Path $LogDir)) {
    New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
}

if (Test-Path $PidFile) {
    Write-Host "[INFO] Existing SKILL cluster detected. Stopping it first..." -ForegroundColor Yellow
    & "$PSScriptRoot\stop-cluster.ps1"
    Start-Sleep -Seconds 3
}

$pids = @()

Write-Host ""
Write-Host "=== Starting agent-e2e-replay Cluster ===" -ForegroundColor Cyan
Write-Host "  Pods:       $NumPods"
Write-Host "  Pod ports:  $StartPort - $($StartPort + $NumPods - 1)"
Write-Host "  LB port:    $LoadBalancerPort"
Write-Host "  Logs:       $LogDir"
Write-Host "  Project:    $ProjectRoot"
Write-Host ""

for ($i = 1; $i -le $NumPods; $i++) {
    $port = $StartPort + $i - 1
    $podName = "pod_$i"
    $logFile = Join-Path $LogDir "$podName.log"

    Write-Host "  Starting $podName on port $port..." -ForegroundColor Green

    Start-Process -FilePath "cmd.exe" `
        -ArgumentList "/c", "set PYTHONUNBUFFERED=1&& python app/main.py --host 0.0.0.0 --port $port >""$logFile"" 2>&1" `
        -WorkingDirectory $ProjectRoot `
        -WindowStyle Hidden
}

$lbLogFile = Join-Path $LogDir "load-balancer.log"
$backendPorts = (1..$NumPods | ForEach-Object { $StartPort + $_ - 1 }) -join ","

Write-Host ""
Write-Host "  Starting load-balancer on port $LoadBalancerPort..." -ForegroundColor Green

Start-Process -FilePath "cmd.exe" `
    -ArgumentList "/c", "set PYTHONUNBUFFERED=1&& python ""$LbScript"" --port $LoadBalancerPort --backends $backendPorts >""$lbLogFile"" 2>&1" `
    -WorkingDirectory $ProjectRoot `
    -WindowStyle Hidden

Write-Host ""
Write-Host "  Waiting for pods to start..." -ForegroundColor DarkGray
Start-Sleep -Seconds 5

$allPorts = @($LoadBalancerPort) + (1..$NumPods | ForEach-Object { $StartPort + $_ - 1 })
$portNames = @{ $LoadBalancerPort = "load-balancer" }
for ($i = 1; $i -le $NumPods; $i++) {
    $portNames[$StartPort + $i - 1] = "pod_$i"
}

foreach ($port in $allPorts) {
    $name = $portNames[$port]
    $netstat = netstat -ano | Select-String ":${port}\s.*LISTENING"
    if ($netstat) {
        $realPid = ($netstat.ToString().Trim() -split '\s+')[-1]
        $pids += "${realPid}:${name}:${port}"
        Write-Host "    $name -> PID $realPid (port $port)" -ForegroundColor DarkGray
    } else {
        Write-Host "    [WARN] $name not listening on port $port" -ForegroundColor Yellow
        $pids += "0:${name}:${port}"
    }
}

$pids | Out-File -FilePath $PidFile -Encoding UTF8

Write-Host ""
Write-Host "=== SKILL Cluster Running ===" -ForegroundColor Cyan
Write-Host "  LB:           http://localhost:$LoadBalancerPort"
for ($i = 1; $i -le $NumPods; $i++) {
    $port = $StartPort + $i - 1
    Write-Host "  pod_$i ->     http://localhost:$port"
}
Write-Host ""
