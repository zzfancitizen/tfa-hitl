<#
.SYNOPSIS
    Start multiple A2A server instances to simulate K8s multi-pod environment.

.DESCRIPTION
    Launches N backend pods on consecutive ports, each writing its own log file
    to test-k8s/logs/pod_N.log. Also starts a load balancer on port 5000.

.PARAMETER NumPods
    Number of server instances to start. Default: 3

.PARAMETER StartPort
    First port number. Instances use StartPort, StartPort+1, ... Default: 5001

.EXAMPLE
    .\test-k8s\start-cluster.ps1
    .\test-k8s\start-cluster.ps1 -NumPods 5 -StartPort 6001
#>

param(
    [int]$NumPods = 3,
    [int]$StartPort = 5001
)

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$LogDir = Join-Path $PSScriptRoot "logs"
$PidFile = Join-Path $LogDir "cluster.pids"

if (-not (Test-Path $LogDir)) {
    New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
}

# Auto-stop existing cluster if running
if (Test-Path $PidFile) {
    Write-Host "[INFO] Existing cluster detected. Stopping it first..." -ForegroundColor Yellow
    & "$PSScriptRoot\stop-cluster.ps1"
    Start-Sleep -Seconds 3
}

$pids = @()

Write-Host ""
Write-Host "=== Starting Treasury Agent Cluster ===" -ForegroundColor Cyan
Write-Host "  Pods:       $NumPods"
Write-Host "  Port range: $StartPort - $($StartPort + $NumPods - 1)"
Write-Host "  Logs:       $LogDir"
Write-Host "  Project:    $ProjectRoot"
Write-Host ""

for ($i = 1; $i -le $NumPods; $i++) {
    $port = $StartPort + $i - 1
    $podName = "pod_$i"
    $logFile = Join-Path $LogDir "$podName.log"

    Write-Host "  Starting $podName on port $port..." -ForegroundColor Green

    # Use cmd /c with 2>&1 for immediate log flushing (OS-level redirect).
    # PYTHONUNBUFFERED=1 ensures Python doesn't buffer stdout.
    # We track the real python PID via netstat after startup.
    Start-Process -FilePath "cmd.exe" `
        -ArgumentList "/c", "set PYTHONUNBUFFERED=1&& python app/main.py --host 0.0.0.0 --port $port >""$logFile"" 2>&1" `
        -WorkingDirectory $ProjectRoot `
        -WindowStyle Hidden
}

# Start load balancer
$lbLogFile = Join-Path $LogDir "load-balancer.log"
$backendPorts = (1..$NumPods | ForEach-Object { $StartPort + $_ - 1 }) -join ","

Write-Host ""
Write-Host "  Starting load-balancer on port 5000..." -ForegroundColor Green

Start-Process -FilePath "cmd.exe" `
    -ArgumentList "/c", "set PYTHONUNBUFFERED=1&& python test-k8s/load-balancer.py --port 5000 --backends $backendPorts >""$lbLogFile"" 2>&1" `
    -WorkingDirectory $ProjectRoot `
    -WindowStyle Hidden

# Wait for all processes to bind their ports, then record real PIDs
Write-Host ""
Write-Host "  Waiting for pods to start..." -ForegroundColor DarkGray
Start-Sleep -Seconds 5

$allPorts = @(5000) + (1..$NumPods | ForEach-Object { $StartPort + $_ - 1 })
$portNames = @{ 5000 = "load-balancer" }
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
Write-Host "=== Cluster Running ===" -ForegroundColor Cyan
Write-Host ""
Write-Host "  Load Balancer (random routing):" -ForegroundColor White
Write-Host "    http://localhost:5000  ->  randomly to pods below" -ForegroundColor White
Write-Host ""
Write-Host "  Pod endpoints:" -ForegroundColor White
for ($i = 1; $i -le $NumPods; $i++) {
    $port = $StartPort + $i - 1
    Write-Host "    pod_$i  ->  http://localhost:$port" -ForegroundColor White
}
Write-Host ""
Write-Host "  View logs (live tail):" -ForegroundColor White
Write-Host "    Get-Content $LogDir\pod_1.log -Wait -Tail 20" -ForegroundColor DarkGray
Write-Host "    Get-Content $LogDir\pod_2.log -Wait -Tail 20" -ForegroundColor DarkGray
Write-Host ""
Write-Host "  Stop cluster:" -ForegroundColor White
Write-Host "    .\test-k8s\stop-cluster.ps1" -ForegroundColor DarkGray
Write-Host ""
