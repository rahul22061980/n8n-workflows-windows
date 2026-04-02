# ============================================================
# BlueDart WhatsApp Automation - Service Startup Script
# Run this after every machine restart
# Usage: Right-click -> "Run with PowerShell"
#        OR from terminal: powershell -ExecutionPolicy Bypass -File start-services.ps1
# ============================================================

$ROOT     = "C:\Myspace\Tech\n8n"
$PYTHON   = "C:\Users\rahul\AppData\Local\Programs\Python\Python313\python.exe"
$EVOL_DIR = "$ROOT\evolution-api"

function Write-Header($msg) {
    Write-Host "`n========================================" -ForegroundColor Cyan
    Write-Host "  $msg" -ForegroundColor Cyan
    Write-Host "========================================" -ForegroundColor Cyan
}

function Wait-ForService($url, $name, $maxSeconds = 30) {
    Write-Host "  Waiting for $name to be ready..." -NoNewline
    $elapsed = 0
    while ($elapsed -lt $maxSeconds) {
        try {
            $response = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
            if ($response.StatusCode -eq 200) {
                Write-Host " READY" -ForegroundColor Green
                return $true
            }
        } catch {}
        Start-Sleep -Seconds 2
        $elapsed += 2
        Write-Host "." -NoNewline
    }
    Write-Host " TIMEOUT" -ForegroundColor Red
    return $false
}

# ---- 1. Evolution API ----------------------------------------
Write-Header "1. Starting Evolution API (port 8080)"
$evolProcess = Get-Process -Name "node" -ErrorAction SilentlyContinue |
    Where-Object { $_.MainWindowTitle -match "evolution" }

if ($evolProcess) {
    Write-Host "  Already running (PID $($evolProcess.Id))" -ForegroundColor Yellow
} else {
    Start-Process -FilePath "cmd.exe" `
        -ArgumentList "/c cd /d `"$EVOL_DIR`" && npm run start" `
        -WindowStyle Minimized
    Write-Host "  Started in background window" -ForegroundColor Green
}
Wait-ForService "http://localhost:8080" "Evolution API" 45

# ---- 2. Python PDF Processor Server --------------------------
Write-Header "2. Starting PDF Processor Server (port 4444)"
$pyProcess = Get-Process -Name "python" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -match "pdf_processor_server" }

# Check if already running
try {
    $health = Invoke-WebRequest -Uri "http://127.0.0.1:4444/health" -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
    Write-Host "  Already running" -ForegroundColor Yellow
} catch {
    Start-Process -FilePath $PYTHON `
        -ArgumentList "`"$ROOT\pdf_processor_server.py`"" `
        -WorkingDirectory $ROOT `
        -WindowStyle Minimized
    Write-Host "  Started in background window" -ForegroundColor Green
    Wait-ForService "http://127.0.0.1:4444/health" "PDF Processor" 20
}

# ---- 3. n8n --------------------------------------------------
Write-Header "3. Starting n8n (port 5678)"
try {
    $n8nCheck = Invoke-WebRequest -Uri "http://localhost:5678/healthz" -UseBasicParsing -TimeoutSec 2 -ErrorAction Stop
    Write-Host "  Already running" -ForegroundColor Yellow
} catch {
    $env:NODE_FUNCTION_ALLOW_BUILTIN = "fs,path,child_process"
    $env:NODE_FUNCTION_ALLOW_EXTERNAL = "child_process,fs"
    $env:NODES_EXCLUDE = "[]"
    $env:N8N_BLOCK_SVC_JS_IMPORT = "false"

    Start-Process -FilePath "cmd.exe" `
        -ArgumentList "/c set NODE_FUNCTION_ALLOW_BUILTIN=fs,path,child_process && npx n8n start" `
        -WorkingDirectory $ROOT `
        -WindowStyle Minimized
    Write-Host "  Started in background window" -ForegroundColor Green
    Wait-ForService "http://localhost:5678/healthz" "n8n" 60
}

# ---- Status Summary ------------------------------------------
Write-Header "Service Status Summary"

$services = @(
    @{ Name = "Evolution API"; Url = "http://localhost:8080" },
    @{ Name = "PDF Processor "; Url = "http://127.0.0.1:4444/health" },
    @{ Name = "n8n           "; Url = "http://localhost:5678/healthz" }
)

foreach ($svc in $services) {
    try {
        $r = Invoke-WebRequest -Uri $svc.Url -UseBasicParsing -TimeoutSec 3 -ErrorAction Stop
        Write-Host "  $($svc.Name)  [UP]" -ForegroundColor Green
    } catch {
        Write-Host "  $($svc.Name)  [DOWN]" -ForegroundColor Red
    }
}

Write-Host "`n  n8n Editor: http://localhost:5678`n" -ForegroundColor Cyan
Write-Host "  All done! Press Enter to open n8n in your browser..." -ForegroundColor White
Read-Host
Start-Process "http://localhost:5678"
