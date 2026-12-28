# Start the three services in their own windows: API :8000, Spring :8080, web :3000.
# Usage (from the repository root): .\scripts\dev.ps1
#   .\scripts\dev.ps1 -CheckOnly    only say what is missing, start nothing
param([switch]$CheckOnly)

$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root ".env"
$problems = @()

# Spring reads its settings from environment variables (SPRING_DATASOURCE_*):
# load .env into this process, the child windows inherit it.
$settings = @{}
if (Test-Path $envFile) {
    Get-Content $envFile | ForEach-Object {
        if ($_ -match '^\s*([^#=\s][^=]*)=(.*)$') {
            $settings[$Matches[1].Trim()] = $Matches[2].Trim().Trim('"', "'")
        }
    }
    foreach ($name in $settings.Keys) {
        [Environment]::SetEnvironmentVariable($name, $settings[$name])
    }
}
else {
    $problems += ".env is missing: copy .env.example to .env and fill it."
}

# Say everything that is missing now, not one crashed window at a time.
if ($settings.Count -gt 0) {
    foreach ($name in @("LLM_PROVIDER", "LLM_MODEL", "GOOGLE_API_KEY", "DATABASE_URL",
            "SPRING_DATASOURCE_URL", "SPRING_DATASOURCE_USERNAME", "SPRING_DATASOURCE_PASSWORD", "JWT_SECRET")) {
        if (-not $settings[$name]) { $problems += "$name is empty in .env." }
    }
    foreach ($name in @("DATABASE_URL", "SPRING_DATASOURCE_URL")) {
        if ($settings[$name] -cmatch '[@/]HOST/') { $problems += "$name still has the example HOST in .env." }
    }
    if ($settings["JWT_SECRET"] -and $settings["JWT_SECRET"].Length -lt 32) {
        $problems += "JWT_SECRET needs 32 characters or more in .env."
    }
}
elseif (Test-Path $envFile) {
    $problems += ".env has no setting (is the file saved?): copy the lines of .env.example and fill them."
}
if (-not (Test-Path (Join-Path $root ".venv"))) {
    $problems += "Python packages are not installed: see 'Run it' in README.md (uv venv, uv pip install)."
}
if (-not (Test-Path (Join-Path $root "frontend/node_modules"))) {
    $problems += "Web packages are not installed: run npm ci in the frontend folder."
}

# Another project on one of our ports would be opened in place of StudyMate.
foreach ($port in @(3000, 8000, 8080)) {
    $busy = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($busy) {
        $id = $busy.OwningProcess
        $program = (Get-Process -Id $id -ErrorAction SilentlyContinue).ProcessName
        $problems += "Port $port is already used by $program (process $id): close that project, or the old StudyMate windows. To force it: Stop-Process -Id $id"
    }
}

if ($problems.Count -gt 0) {
    Write-Host "Not ready yet:" -ForegroundColor Yellow
    foreach ($problem in $problems) { Write-Host "  - $problem" }
    exit 1
}
Write-Host "Settings and packages: OK"
if ($CheckOnly) { exit 0 }

$api = "Set-Location '$root'; uv run uvicorn api.main:app --reload --port 8000"
$core = "Set-Location '$(Join-Path $root 'core')'; .\mvnw.cmd spring-boot:run"
$web = "Set-Location '$(Join-Path $root 'frontend')'; npm run dev"
foreach ($command in @($api, $core, $web)) {
    Start-Process powershell -ArgumentList "-NoExit", "-Command", $command
}

# Wait for each service, then open the site (the first start downloads the e5 model).
$waiting = [ordered]@{
    "Web    http://localhost:3000" = "http://localhost:3000/login"
    "Spring http://localhost:8080" = "http://localhost:8080/api/health"
    "API    http://localhost:8000" = "http://localhost:8000/health"
}
Write-Host "Starting, please wait (up to 5 minutes the first time)..."
$deadline = (Get-Date).AddMinutes(5)
while ($waiting.Count -gt 0 -and (Get-Date) -lt $deadline) {
    foreach ($name in @($waiting.Keys)) {
        try {
            Invoke-WebRequest $waiting[$name] -UseBasicParsing -TimeoutSec 10 | Out-Null
            Write-Host "  ready: $name" -ForegroundColor Green
            $waiting.Remove($name)
        }
        catch { }  # not started yet: try again
    }
    if ($waiting.Count -gt 0) { Start-Sleep -Seconds 2 }
}
if ($waiting.Count -gt 0) {
    Write-Host "No answer yet, read the error in the window of:" -ForegroundColor Yellow
    foreach ($name in $waiting.Keys) { Write-Host "  - $name" }
    exit 1
}
Write-Host "Everything is ready: http://localhost:3000"
Start-Process "http://localhost:3000"
