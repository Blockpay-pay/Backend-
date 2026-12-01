#!/usr/bin/env python3
"""
BlockPay Soroban Contract Compilation & Testnet Deployment Script
Automates:
1. Compiling the Soroban smart contract to wasm32-unknown-unknown release binary.
2. Generating and funding a Testnet deployer identity via Friendbot.
3. Deploying the compiled contract to Stellar Testnet.
4. Initializing the contract with admin authorization.
5. Updating .env with the deployed SOROBAN_PAYROLL_CONTRACT_ID.
"""

import os
import sys
import shutil
import subprocess
import requests
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CONTRACTS_DIR = BASE_DIR / 'Contracts'
WASM_PATH = CONTRACTS_DIR / 'target' / 'wasm32-unknown-unknown' / 'release' / 'blockpay_payroll_contract.wasm'
ENV_FILE = BASE_DIR / '.env'

def log(msg, symbol="👉"):
    print(f"\n{symbol} {msg}")

def run_cmd(cmd, cwd=None):
    cmd_str = " ".join(cmd) if isinstance(cmd, list) else cmd
    print(f"   Executing: {cmd_str}")
    res = subprocess.run(cmd, cwd=cwd, shell=isinstance(cmd, str), capture_output=True, text=True)
    if res.returncode != 0:
        print(f"   ❌ Command failed (code {res.returncode}):")
        if res.stdout:
            print(f"   stdout:\n{res.stdout}")
        if res.stderr:
            print(f"   stderr:\n{res.stderr}")
        return False, res.stdout, res.stderr
    return True, res.stdout, res.stderr

def find_cargo():
    home = Path.home()
    toolchain_cargo = home / ".rustup" / "toolchains" / "stable-x86_64-pc-windows-msvc" / "bin" / "cargo.exe"
    if toolchain_cargo.exists():
        return str(toolchain_cargo)
    cargo_bin = home / ".cargo" / "bin" / "cargo.exe"
    if cargo_bin.exists():
        return str(cargo_bin)
    return shutil.which("cargo") or "cargo"

def step_1_compile():
    log("Step 1: Compiling Soroban Smart Contract to WebAssembly...", "🛠️")
    cargo_bin = find_cargo()
    if not cargo_bin:
        log("Cargo (Rust toolchain) was not found in PATH. Please ensure Rust is installed.", "❌")
        return False

    success, stdout, stderr = run_cmd(
        [cargo_bin, "build", "--target", "wasm32-unknown-unknown", "--release"],
        cwd=str(CONTRACTS_DIR)
    )
    if not success:
        log("Compilation failed. Ensure target wasm32-unknown-unknown is added via 'rustup target add wasm32-unknown-unknown'.", "❌")
        return False

    if not WASM_PATH.exists():
        log(f"WASM binary not found at expected path: {WASM_PATH}", "❌")
        return False

    size_kb = WASM_PATH.stat().st_size / 1024
    log(f"WASM built successfully! Path: {WASM_PATH} ({size_kb:.1f} KB)", "✅")

    stellar_cli = shutil.which("stellar") or shutil.which("soroban")
    opt_wasm = CONTRACTS_DIR / 'target' / 'wasm32-unknown-unknown' / 'release' / 'blockpay_payroll_contract.optimized.wasm'
    if stellar_cli:
        log("Optimizing WASM binary for Soroban VM compatibility...", "⚡")
        run_cmd([stellar_cli, "contract", "optimize", "--wasm", str(WASM_PATH)])
        if opt_wasm.exists():
            log(f"Optimized WASM generated: {opt_wasm} ({opt_wasm.stat().st_size / 1024:.1f} KB)", "✅")

    return True

def step_2_deploy():
    log("Step 2: Deploying to Stellar Testnet...", "🚀")

    stellar_cli = shutil.which("stellar") or shutil.which("soroban")
    if not stellar_cli:
        log("Stellar CLI not found in PATH.", "⚠️")
        log("To install Stellar CLI: cargo install --locked stellar-cli --features opt", "ℹ️")
        log("Alternatively, deploy via python-stellar-sdk or Stellar Laboratory.", "ℹ️")
        return False

    log(f"Found Stellar CLI at: {stellar_cli}", "🔍")

    # Ensure testnet identity exists
    log("Setting up Testnet deployer identity 'blockpay-admin'...", "🔑")
    ok, admin_addr, _ = run_cmd([stellar_cli, "keys", "address", "blockpay-admin"])
    if not ok or not admin_addr.strip():
        run_cmd([stellar_cli, "keys", "generate", "--network", "testnet", "--fund", "blockpay-admin"])
        ok, admin_addr, _ = run_cmd([stellar_cli, "keys", "address", "blockpay-admin"])

    admin_address = admin_addr.strip() if ok else ""
    if admin_address:
        log(f"Deployer Address: {admin_address}", "👤")

    # Deploy contract using optimized wasm if available
    opt_wasm = CONTRACTS_DIR / 'target' / 'wasm32-unknown-unknown' / 'release' / 'blockpay_payroll_contract.optimized.wasm'
    wasm_to_deploy = opt_wasm if opt_wasm.exists() else WASM_PATH

    log(f"Deploying contract WASM ({wasm_to_deploy.name}) to Testnet...", "📦")
    ok, deploy_out, deploy_err = run_cmd([
        stellar_cli, "contract", "deploy",
        "--wasm", str(wasm_to_deploy),
        "--source", "blockpay-admin",
        "--network", "testnet"
    ])

    if not ok:
        log("Deployment failed via Stellar CLI.", "❌")
        return False

    # Extract contract ID from output (e.g. CDISJ...)
    contract_id = ""
    for line in deploy_out.strip().splitlines():
        trimmed = line.strip()
        if trimmed.startswith("C") and len(trimmed) == 56:
            contract_id = trimmed
            break
    if not contract_id:
        contract_id = deploy_out.strip().splitlines()[-1].strip()

    log(f"Contract Deployed! Contract ID: {contract_id}", "🎉")

    # Initialize contract if admin address is known
    if admin_address:
        log("Initializing contract with admin address...", "⚙️")
        init_ok, _, _ = run_cmd([
            stellar_cli, "contract", "invoke",
            "--id", contract_id,
            "--source", "blockpay-admin",
            "--network", "testnet",
            "--",
            "initialize",
            "--admin", admin_address
        ])
        if init_ok:
            log("Contract successfully initialized!", "✅")

    # Update .env
    update_env(contract_id)
    return contract_id

def update_env(contract_id):
    log(f"Updating .env with SOROBAN_PAYROLL_CONTRACT_ID={contract_id}", "📝")
    if not ENV_FILE.exists():
        return

    content = ENV_FILE.read_text(encoding='utf-8')
    lines = content.splitlines()
    updated = False
    new_lines = []
    for line in lines:
        if line.startswith("SOROBAN_PAYROLL_CONTRACT_ID="):
            new_lines.append(f"SOROBAN_PAYROLL_CONTRACT_ID={contract_id}")
            updated = True
        else:
            new_lines.append(line)

    if not updated:
        new_lines.append(f"SOROBAN_PAYROLL_CONTRACT_ID={contract_id}")

    ENV_FILE.write_text("\n".join(new_lines) + "\n", encoding='utf-8')
    log("Saved to .env!", "✅")

def main():
    print("=" * 60)
    print("   BlockPay Soroban Contract Compilation & Testnet Deployer")
    print("=" * 60)

    compiled = step_1_compile()
    if not compiled:
        print("\n❌ Contract compilation failed. Exiting.")
        sys.exit(1)

    deployed = step_2_deploy()
    if deployed:
        print("\n" + "=" * 60)
        print(f"🎉 CONTRACT DEPLOYMENT COMPLETE!")
        print(f"Contract ID: {deployed}")
        print(f"Explorer URL: https://stellar.expert/explorer/testnet/contract/{deployed}")
        print("=" * 60)
    else:
        print("\n" + "=" * 60)
        print("ℹ️ Contract compiled to WASM successfully at:")
        print(f"   {WASM_PATH}")
        print("\nTo deploy manually using Stellar CLI:")
        print(f"   stellar keys generate --network testnet --fund blockpay-admin")
        print(f"   stellar contract deploy --wasm {WASM_PATH} --source blockpay-admin --network testnet")
        print("=" * 60)

if __name__ == "__main__":
    main()
