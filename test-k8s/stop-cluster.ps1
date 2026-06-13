<#
.SYNOPSIS
    Stop all A2A server instances started by start-cluster.ps1.

.DESCRIPTION
    Kills tracked python processes and verifies ports are released.

.PARAMETER CleanLogs
    Also remove all log files after stopping.

.EXAMPLE
    .\test-k8s\stop-cluster.ps1
    .\test-k8s\stop-cluster.ps1 -CleanLogs
#>

param(
    [switch]$CleanLogs
)

$LogDir = Join-Path $PSScriptRoot "logs"
$PidFile = Join-Path $LogDir "cluster.pids"

if (-not (Test-Path $PidFile)) {
    Write-Host "[INFO] No cluster.pids found. Nothing to stop." -ForegroundColor Yellow
    exit 0
}

$lines = Get-Content $PidFile | Where-Object { $_.Trim() -ne "" }

Write-Host ""
Write-Host "=== Stopping Treasury Agent Cluster ===" -ForegroundColor Cyan
Write-Host ""

$stoppedCount = 0
$ports = @()

foreach ($line in $lines) {
    $parts = $line.Trim().Split(":")
    $pidInt = [int]$parts[0]
    $podName = if ($parts.Length -gt 1) { $parts[1] } else { "unknown" }
    $port = if ($parts.Length -gt 2) { $parts[2] } else { $null }

    if ($port) { $ports += $port }

    if ($pidInt -eq 0) {
        Write-Host "  [SKIP] $podName - no PID recorded" -ForegroundColor DarkGray
        continue
    }

    try {
        Get-Process -Id $pidInt -ErrorAction Stop | Out-Null
        taskkill /PID $pidInt /T /F 2>$null | Out-Null
        Write-Host "  [KILLED] $podName (PID $pidInt, port $port)" -ForegroundColor Red
        $stoppedCount++
    } catch {
        Write-Host "  [GONE] $podName (PID $pidInt) - already exited" -ForegroundColor DarkGray
    }
}

# Kill any orphans still holding our ports (catches cmd.exe parent processes)
foreach ($port in $ports) {
    $netstat = netstat -ano | Select-String ":${port}\s.*LISTENING"
    if ($netstat) {
        $orphanPid = ($netstat.ToString().Trim() -split '\s+')[-1]
        taskkill /PID $orphanPid /T /F 2>$null | Out-Null
        Write-Host "  [ORPHAN] Killed PID $orphanPid on port $port" -ForegroundColor Yellow
        $stoppedCount++
    }
}

Remove-Item $PidFile -Force

if ($CleanLogs) {
    Start-Sleep -Milliseconds 500
    Get-ChildItem $LogDir -Filter "*.log" | Remove-Item -Force -ErrorAction SilentlyContinue
    Write-Host "  Log files cleaned." -ForegroundColor DarkGray
}

# Verify all ports are free
Start-Sleep -Seconds 1
Write-Host ""
$allClean = $true
foreach ($port in $ports) {
    $stillListening = netstat -ano | Select-String ":${port}\s.*LISTENING"
    if ($stillListening) {
        $allClean = $false
        Write-Host "  [WARN] Port $port still in use!" -ForegroundColor Yellow
    }
}

if ($allClean) {
    Write-Host "  [OK] All ports released." -ForegroundColor Green
}

Write-Host ""
Write-Host "=== Cluster Stopped ($stoppedCount processes terminated) ===" -ForegroundColor Cyan
Write-Host ""
