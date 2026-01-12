# Prefect Environment Variable Setup
# Run this before starting your automation

# Set Prefect API URL
$env:PREFECT_API_URL = "https://prefect.techclarity.in/api"

Write-Host "✅ Environment variable set:" -ForegroundColor Green
Write-Host "   PREFECT_API_URL = $env:PREFECT_API_URL" -ForegroundColor Cyan

# Verify Prefect server is running
Write-Host "`nChecking Prefect server status..." -ForegroundColor Yellow
$serverStatus = docker ps --filter "name=prefect-server" --format "{{.Status}}"

if ($serverStatus) {
    Write-Host "✅ Prefect server is running: $serverStatus" -ForegroundColor Green
} else {
    Write-Host "❌ Prefect server not running. Starting it..." -ForegroundColor Red
    docker start prefect-server
    Write-Host "Waiting 10 seconds for server to start..." -ForegroundColor Yellow
    Start-Sleep -Seconds 10
}

# Test API connection
Write-Host "`nTesting API connection..." -ForegroundColor Yellow
try {
    $response = Invoke-WebRequest -Uri "https://prefect.techclarity.in/api/health" -UseBasicParsing -ErrorAction Stop
    Write-Host "✅ API is accessible: Status $($response.StatusCode)" -ForegroundColor Green
} catch {
    Write-Host "❌ Cannot reach API. Please check if Prefect server is running." -ForegroundColor Red
    Write-Host "   Try: docker restart prefect-server" -ForegroundColor Yellow
    exit 1
}

Write-Host "`n🚀 Ready to start automation!" -ForegroundColor Green
Write-Host "   Run: python src\main.py" -ForegroundColor Cyan
Write-Host "   Dashboard: http://localhost:4200`n" -ForegroundColor Cyan

