# BlockPay Soroban Contract Compilation & Testnet Deployment (PowerShell)
Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "  BlockPay Soroban Contract Compilation & Deploy (Testnet) " -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$projectRoot = Split-Path -Parent $scriptDir
$wasmPath = Join-Path $scriptDir "target\wasm32-unknown-unknown\release\blockpay_payroll_contract.wasm"

# 1. Compile
Write-Host "`n[1/3] Compiling Contract to WASM..." -ForegroundColor Yellow
Set-Location $scriptDir
cargo build --target wasm32-unknown-unknown --release

if ($LASTEXITCODE -ne 0) {
    Write-Host "Error: Cargo compilation failed. Ensure wasm32 target is installed:" -ForegroundColor Red
    Write-Host "  rustup target add wasm32-unknown-unknown" -ForegroundColor Gray
    exit $LASTEXITCODE
}

Write-Host "WASM compiled successfully: $wasmPath" -ForegroundColor Green

# 2. Check Stellar CLI
Write-Host "`n[2/3] Checking Stellar CLI..." -ForegroundColor Yellow
$stellarCmd = Get-Command stellar -ErrorAction SilentlyContinue
if (-not $stellarCmd) {
    $stellarCmd = Get-Command soroban -ErrorAction SilentlyContinue
}

if (-not $stellarCmd) {
    Write-Host "Stellar CLI not found in PATH." -ForegroundColor DarkYellow
    Write-Host "WASM binary is compiled and ready for deployment at:" -ForegroundColor Cyan
    Write-Host "  $wasmPath" -ForegroundColor White
    Write-Host "`nTo install Stellar CLI, run:" -ForegroundColor Gray
    Write-Host "  cargo install --locked stellar-cli --features opt" -ForegroundColor Gray
    exit 0
}

# 3. Deploy
Write-Host "`n[3/3] Deploying to Stellar Testnet..." -ForegroundColor Yellow
stellar keys generate --network testnet --fund blockpay-admin -ErrorAction SilentlyContinue
$contractId = (stellar contract deploy --wasm $wasmPath --source blockpay-admin --network testnet).Trim()

if ($contractId) {
    Write-Host "`n==========================================================" -ForegroundColor Green
    Write-Host "  CONTRACT DEPLOYED SUCCESSFULLY!" -ForegroundColor Green
    Write-Host "  Contract ID: $contractId" -ForegroundColor White
    Write-Host "  Explorer: https://stellar.expert/explorer/testnet/contract/$contractId" -ForegroundColor Cyan
    Write-Host "==========================================================" -ForegroundColor Green

    # Update .env
    $envPath = Join-Path $projectRoot ".env"
    if (Test-Path $envPath) {
        $envContent = Get-Content $envPath
        $updated = $false
        $newContent = $envContent | ForEach-Object {
            if ($_ -match "^SOROBAN_PAYROLL_CONTRACT_ID=") {
                $updated = $true
                "SOROBAN_PAYROLL_CONTRACT_ID=$contractId"
            } else {
                $_
            }
        }
        if (-not $updated) {
            $newContent += "SOROBAN_PAYROLL_CONTRACT_ID=$contractId"
        }
        $newContent | Set-Content $envPath
        Write-Host "Updated .env with SOROBAN_PAYROLL_CONTRACT_ID=$contractId" -ForegroundColor Green
    }
} else {
    Write-Host "Deployment failed. Check network connectivity or Stellar CLI output." -ForegroundColor Red
}
