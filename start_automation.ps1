# Start Echo Automation with Prefect
# This script sets up the environment and starts the automation

# Set Prefect API URL
$env:PREFECT_API_URL = "https://prefect.techclarity.in/api"

Write-Host "============================================" -ForegroundColor Cyan
Write-Host "  Echo Automation with Prefect" -ForegroundColor Cyan  
Write-Host "============================================`n" -ForegroundColor Cyan

# Check Prefect server
Write-Host "Checking Prefect server..." -ForegroundColor Yellow
$serverStatus = docker ps --filter "name=prefect-server" --format "{{.Status}}"

if ($serverStatus) {
    Write-Host "✅ Prefect server: $serverStatus" -ForegroundColor Green
} else {
    Write-Host "⚠️  Starting Prefect server..." -ForegroundColor Yellow
    docker start prefect-server | Out-Null
    Start-Sleep -Seconds 10
    Write-Host "✅ Prefect server started" -ForegroundColor Green
}

# Test API
Write-Host "Testing API connection..." -ForegroundColor Yellow
try {
    $null = Invoke-WebRequest -Uri "https://prefect.techclarity.in/api/health" -UseBasicParsing -TimeoutSec 5 -ErrorAction Stop
    Write-Host "✅ API is accessible" -ForegroundColor Green
} catch {
    Write-Host "❌ Cannot reach Prefect API" -ForegroundColor Red
    Write-Host "   Try restarting: docker restart prefect-server`n" -ForegroundColor Yellow
    exit 1
}

Write-Host "`n📊 Dashboard: http://localhost:4200" -ForegroundColor Cyan
Write-Host "🚀 Starting automation...`n" -ForegroundColor Green

# Navigate and start
Set-Location D:\Project\Echo
python src\main.py

