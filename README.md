# BlockPay 2.0 – Business Payroll & Invoice Reconciliation on Stellar

BlockPay 2.0 is an enterprise-grade, non-custodial payroll scheduling and invoice reconciliation platform. It enables businesses to manage recurring payments, atomic batch disbursements, and partial invoice settlements using **simulated USDC on Stellar Testnet** and **Soroban smart contracts**.

---

## What's New in Version 2.0

Version 2.0 significantly expands the payroll and invoicing lifecycle:

1. **Recurring Payroll Setup & Scheduling**:
   - Create recurring payroll schedules with configurable frequency (`WEEKLY`, `BI_WEEKLY`, `SEMI_MONTHLY`, `MONTHLY`).
   - Assign team members, contractors, and freelancers with custom assigned payment amounts in USDC.
   - Define schedule start and end dates, project upcoming payment cycles (`upcoming-cycles`), and pause/resume schedules on demand.
2. **Automated & Manual Payroll Batch Generation**:
   - Generate `PayrollRun` batches from configured recurring schedules with one click (`POST /api/payroll-schedules/{id}/generate-batch/`).
   - Automatically advances the schedule to subsequent payment cycles.
   - Review pending recipients, amounts, and manage batches across lifecycle states (`SCHEDULED`, `DRAFT`, `READY`, `APPROVED`, `PROCESSING`, `COMPLETED`).
3. **Soroban Payroll Authorization & Duplicate Execution Protection**:
   - Enforce authorized business approval before any payroll execution (`POST /api/payroll-runs/{id}/approve/`).
   - Strict execution guard: unapproved batches **cannot** be executed (`400 Bad Request`).
   - **Duplicate Batch Protection**: Prevents double execution if the batch was already completed.
   - **Duplicate Transaction Protection**: Verifies that submitted transaction hashes have not already been executed or recorded on-chain.
   - Concurrency-safe state locking via `select_for_update`.
4. **Invoice Payment Tracking & Outstanding Balances**:
   - Real-time tracking of invoice payment status: `PENDING`, `PARTIALLY_PAID`, and `PAID`.
   - Continuous automatic calculation of `paid_amount` and `remaining_balance`.
5. **Partial Payment Reconciliation**:
   - Accept multiple partial payments against a single invoice (`POST /api/invoices/{id}/reconcile/`).
   - Granular partial payment audit trail per invoice (`GET /api/invoices/{id}/payments/`).
   - **Over-crediting Protection**: Payments exceeding remaining invoice balance are rejected.
   - **Duplicate Reconciliation Protection**: Duplicate transaction hashes cannot be reconciled more than once globally.
   - Aggregate reconciliation analytics via `GET /api/invoices/reconciliation-summary/`.

---

## Interactive Swagger & OpenAPI Documentation

BlockPay 2.0 features fully typed, auto-generated OpenAPI 3.0 schemas powered by `drf-spectacular`:

- **Interactive Swagger UI**: [`http://127.0.0.1:8000/api/docs/`](http://127.0.0.1:8000/api/docs/) (Root `/` redirects directly here)
- **Interactive ReDoc UI**: [`http://127.0.0.1:8000/api/redoc/`](http://127.0.0.1:8000/api/redoc/) (pinned to stable ReDoc v2.1.5 CDN bundle)
- **Raw OpenAPI 3.0 Schema**: [`http://127.0.0.1:8000/api/schema/`](http://127.0.0.1:8000/api/schema/)

### Swagger / OpenAPI Settings
Configured in `BlockPay/settings.py`:
```python
SPECTACULAR_SETTINGS = {
    'TITLE': 'BlockPay API',
    'DESCRIPTION': 'Business payroll scheduling, batch settlement, and invoice partial payment reconciliation platform using simulated USDC on Stellar Testnet and Soroban smart contracts.',
    'VERSION': '2.0.0',
    # Pin to a stable version without the import.meta bundle bug:
    'REDOC_DIST': 'https://cdn.jsdelivr.net/npm/redoc@2.1.5',
    'SERVE_INCLUDE_SCHEMA': False,
    'COMPONENT_SPLIT_REQUEST': True,
    'SCHEMA_PATH_PREFIX': '/api/',
    'SECURITY': [
        {'TokenAuth': []},
        {'ClientKeyAuth': []},
    ],
    'APPEND_COMPONENTS': {
        'securitySchemes': {
            'TokenAuth': {
                'type': 'apiKey',
                'in': 'header',
                'name': 'Authorization',
                'description': 'Token-based authentication. Format: "Token <auth_token>"',
            },
            'ClientKeyAuth': {
                'type': 'apiKey',
                'in': 'header',
                'name': 'X-BlockPay-Client-Key',
                'description': 'Client application lockdown key required for direct API calls',
            },
        }
    },
}
```

---

## Architecture Overview

```
                          ┌────────────────────────┐
                          │     React Frontend     │
                          │   (Vite + React 19)    │
                          └──────────┬─────────────┘
                                     │
                 Origin Check & Header: X-BlockPay-Client-Key
                                     │
                          ┌──────────▼─────────────┐
                          │  Client Lockdown Guard │
                          └──────────┬─────────────┘
                                     │
                          ┌──────────▼─────────────┐
                          │    BlockPay REST API   │
                          │   (Django 5 + DRF +    │
                          │   drf-spectacular 2.0) │
                          └────┬──────────────┬────┘
                               │              │
                   Stellar RPC │              │ Non-Custodial Wallet Signing
                   & Horizon   │              │ (Stellar Wallets Kit)
                               │              │
             ┌─────────────────▼───┐      ┌───▼──────────────────────┐
             │ Stellar Horizon API │      │ Soroban Payroll Contract │
             │   (Stellar Testnet) │      │      (Rust Smart Contract)│
             └─────────────────────┘      └──────────────────────────┘
```

---

## Directory Structure

```
BlockPay/
├── BlockPay/                      # Django project configuration
│   ├── settings.py                # Security, DRF, CORS, Stellar & Spectacular settings
│   ├── urls.py                    # Root URL router
│   ├── wsgi.py / asgi.py
├── api/                           # Backend application (2.0)
│   ├── models.py                  # Models: PayrollSchedule, Recipient, PayrollRun, Invoice, InvoicePayment, TransactionRecord
│   ├── serializers.py             # DRF serializers with input sanitization and schema extensions
│   ├── views.py                   # Viewsets for recurring schedules, payroll batches, invoices, and reconciliation
│   ├── permissions.py             # Multi-tenant and client-lockdown permissions
│   ├── utils.py                   # Frequency date math, Stellar address & transaction validators
│   ├── middleware/
│   │   ├── client_lockdown.py     # Blocks unauthorized scripts and origins
│   │   ├── rate_limit.py          # High-performance sliding-window rate limiter
│   │   └── logging_middleware.py  # Structured request and timing logger
│   ├── services/
│   │   ├── stellar_service.py     # Horizon API queries and verification
│   │   └── soroban_service.py     # Soroban RPC and contract invocation builder
│   ├── migrations/                # Database migrations
│   └── tests.py                   # Comprehensive 2.0 unit and integration test suite (17 tests)
├── Contracts/                     # Soroban smart contract
│   ├── Cargo.toml                 # Rust dependencies (soroban-sdk)
│   ├── Makefile                   # Build and test shortcuts
│   ├── deploy_testnet.py          # Automated compilation & testnet deployer
│   ├── deploy.ps1                 # PowerShell compilation & deploy script
│   └── src/
│       ├── lib.rs                 # Contract methods (create_batch, fund_batch, execute_batch, pay_invoice)
│       ├── datatypes.rs           # Contract state and storage keys
│       ├── events.rs              # Event emitters
│       └── test.rs                # Comprehensive contract unit tests (18 tests passing)
├── Dockerfile                     # Multi-stage production container build
├── docker-compose.yml             # Local Docker deployment (API + PostgreSQL 16 + Redis 7)
├── requirements.txt               # Pinned Python dependencies
├── .env.example                   # Environment configuration template
└── README.md
```

---

## Quickstart Guide

### Option 1: Running with Docker Compose (Recommended)

Run the full stack (Django API, PostgreSQL 16, and Redis 7):

```bash
# Build and launch containers in background
docker compose up --build -d

# Check running container status
docker ps

# Check API health
curl -s -H "X-BlockPay-Client-Key: bp_sec_mvp_2026_stellar_live" \
     -H "Origin: http://localhost:3000" \
     http://localhost:8000/api/network/info/
```

### Option 2: Running Locally with Virtual Environment

Ensure you have Python 3.12+ installed:

```bash
# Clone the repository
cd BlockPay

# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Run database migrations
python manage.py migrate

# Start the development server
python manage.py runserver 127.0.0.1:8000
```

---

## API Endpoints Reference (Version 2.0)

All protected endpoints require the client header `X-BlockPay-Client-Key: bp_sec_mvp_2026_stellar_live` and `Authorization: Token <token>`.

| Method | Endpoint | Description | Auth Required |
|---|---|---|---|
| `POST` | `/api/auth/register/` | Register new business account | No |
| `POST` | `/api/auth/login/` | Log in with username and password | No |
| `POST` | `/api/auth/challenge/` | Request wallet sign-in nonce challenge | No |
| `POST` | `/api/auth/wallet-verify/` | Verify wallet signature and obtain token | No |
| `GET` | `/api/dashboard/summary/` | Aggregated 2.0 metrics (schedules, invoices, volume) | Yes |
| **Recurring Schedules** | | | |
| `GET/POST`| `/api/payroll-schedules/` | List and create recurring payroll schedules | Yes |
| `GET/PUT/DEL`| `/api/payroll-schedules/{id}/` | Retrieve, update, or delete schedule | Yes |
| `POST` | `/api/payroll-schedules/{id}/generate-batch/` | Generate PayrollRun batch from schedule & advance cycle | Yes |
| `GET` | `/api/payroll-schedules/{id}/upcoming-cycles/` | Forecast upcoming payment cycle dates and totals | Yes |
| `POST` | `/api/payroll-schedules/{id}/pause/` | Pause recurring schedule | Yes |
| `POST` | `/api/payroll-schedules/{id}/resume/` | Resume recurring schedule | Yes |
| **Payroll Batches** | | | |
| `GET/POST`| `/api/payroll-runs/` | List (with `?status=` filter) and create payroll runs | Yes |
| `POST` | `/api/payroll-runs/{id}/add-item/` | Add recipient line item to draft payroll | Yes |
| `POST` | `/api/payroll-runs/{id}/approve/` | Authorize and approve payroll run for settlement | Yes |
| `GET` | `/api/payroll-runs/{id}/prepare-execution/` | Get transaction payload for wallet signing | Yes |
| `POST` | `/api/payroll-runs/{id}/execute/` | Execute batch on Stellar (duplicate protected) | Yes |
| **Invoices & Reconciliation** | | | |
| `GET/POST`| `/api/invoices/` | List (with `?status=` filter) and create invoices | Yes |
| `POST` | `/api/invoices/{id}/reconcile/` | Reconcile partial or full payment with tx hash | Yes |
| `POST` | `/api/invoices/{id}/pay/` | Settle invoice with Stellar tx hash (delegates to reconcile) | Yes |
| `GET` | `/api/invoices/{id}/payments/` | Retrieve partial payment audit trail for invoice | Yes |
| `GET` | `/api/invoices/reconciliation-summary/`| Aggregate invoice reconciliation statistics | Yes |
| **Audit Ledger & Network** | | | |
| `GET` | `/api/transactions/` | On-chain audit ledger entries | Yes |
| `POST` | `/api/transactions/verify/` | Verify transaction hash via Stellar Horizon | Yes |
| `GET` | `/api/network/info/` | Testnet USDC and contract addresses | No |
| `GET` | `/api/network/balance/` | Query XLM and USDC balance of an address | No |
| `GET` | `/api/docs/` | Interactive Swagger UI | No |
| `GET` | `/api/redoc/` | ReDoc API documentation (v2.1.5) | No |
| `GET` | `/api/schema/` | Raw OpenAPI 3.0 schema | No |

---

## Soroban Smart Contract Details (Stellar Testnet)

- **Contract ID**: `CA2JGGJD5CSYUVKUJKEU6DB74MFNQGNRWIYCOEK2PVMJL4QCOFPOLUIK`
- **Explorer**: [View on Stellar Expert](https://stellar.expert/explorer/testnet/contract/CA2JGGJD5CSYUVKUJKEU6DB74MFNQGNRWIYCOEK2PVMJL4QCOFPOLUIK)
- **Admin Deployer Key**: `GBQ7WZJGH7THCOIHFRAQCHAURZRXDCTHHJKAK3QGSOQOZTBG3CK4IVS6`

---

## Running Automated Tests

```bash
# Run backend Django 2.0 test suite locally (17 tests)
python manage.py test

# Run backend test suite inside Docker container
docker exec blockpay-api python manage.py test

# Run Soroban contract tests (18 tests)
cd Contracts && cargo test
```
