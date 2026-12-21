# MyJobPortal — Getting Started

## Overview
MyJobPortal is a FastAPI-based application for job portal matching, application management,
batch processing, billing, and agent orchestration. This guide covers local development
setup, running the application, and verifying it's working.

---

## Prerequisites

| Component | Version | Notes |
|-----------|---------|-------|
| Python | >=3.11 | Tested on 3.13 |
| PostgreSQL | >=15 | `myjobportal` database |
| Redis | >=7 | For caching/queues (default: `redis://localhost:6379/0`) |
| MinIO (S3-compatible) | >=9 | Local storage for signed URLs (default: `http://localhost:9000`) |
| Node.js (optional) | >=18 | For frontend dev server (React at `http://localhost:5173`) |

## 1. Environment Setup

### 1.1 Clone the repository
```bash
git clone https://github.com/mdkhalid/Myjobportal.git
cd myjobportal
```

### 1.2 Create a virtual environment
```bash
python -m venv .venv
# Windows:
.\.venv\Scripts\activate
# macOS/Linux:
source .venv/bin/activate
```

### 1.3 Install dependencies
```bash
cd apps/api
pip install -r requirements.txt
```

### 1.4 Configure environment variables
Copy the example env file and adjust as needed:
```bash
# The application expects .env in the app/ directory
# If none exists, it will use the hardcoded defaults from app/core/config.py
copy .\..\templates\.env .venv\.env  # if you have a template
# Or manually create:
type nul > .env
# Or just rely on the defaults (see config.py)
```

The default `.env`-less configuration (from `app/core/config.py`) uses:

| Variable | Default | Description |
|----------|---------|-------------|
| `database_url` | `postgresql+asyncpg://myjobportal:myjobportal_dev@localhost:15432/myjobportal` | Primary DB |
| `database_url_read` | `None` (falls back to database_url) | Read replica |
| `pgbouncer_dsn` | `None` | PgBouncer for connection pooling |
| `redis_url` | `redis://localhost:6379/0` | Redis cache/queue |
| `s3_endpoint` | `http://localhost:9000` | MinIO S3 compatible |
| `s3_bucket` | `myjobportal` | S3 bucket name |
| `s3_access_key` | `minioadmin` | MinIO access key |
| `s3_secret_key` | `minioadmin_dev` | MinIO secret key |
| `secret_key` | `change-me-in-production` | **Change this for production!** |
| `monthly_budget_usd` | `50.0` | Default budget ceiling |
| `feature_browser_worker` | `False` | Feature flag |
| `feature_auto_apply` | `False` | Feature flag |
| `BILLING_WEBHOOK_SECRET` | `` (empty) | **Critical: must set for webhook to work** — empty = 503 fail-closed |

### 1.5 Required external services

#### PostgreSQL
```bash
# Create the database
createdb myjobportal

# Or via Docker:
docker run -e POSTGRES_DB=myjobportal -e POSTGRES_USER=myjobportal -e POSTGRES_PASSWORD=myjobportal -p 15432:5432 -d postgres:15
```

#### Redis
```bash
# Via Docker:
docker run -p 6379:6379 -d redis:7

# Or if using Docker Compose (check docker-compose.yml if present):
docker-compose up -d
```

#### MinIO (S3-compatible object storage)
```bash
# Via Docker:
docker run -p 9000:9000 -p 9001:9001 \
  -e MINIO_ROOT_USER=minioadmin -e MINIO_ROOT_PASSWORD=minioadmin \
  -d minio/minio server /data --console-address localhost:9001

# Create the bucket:
mc alias set local http://localhost:9000 minioadmin minioadmin
mc mb local/myjobportal
```

---

## 2. Running the Application

### 2.1 Start the API server
```bash
# From the apps/api directory
cd apps/api

# Start with uvicorn
uvicorn app.main:create_app --host 0.0.0.0 --port 8000 --reload
```

**Alternative: Use the convenience script**
```bash
# From the project root
./.venv/Scripts/start_api.sh  # Windows
# Or:
. .venv/bin/activate && python -m uvicorn app.main:create_app --host 0.0.0.0 --port 8000 --reload
```

The API will be available at `http://localhost:8000`.

### 2.2 Verify the server is running
```bash
curl http://localhost:8000/healthz
# Expected: {"status":"ok"}

curl http://localhost:8000/readyz
# Expected: {"status":"ready","database":"ok"}  (if DB is up)
```

### 2.3 Access the API docs
- **Swagger UI**: `http://localhost:8000/docs`
- **ReDoc**: `http://localhost:8000/redoc`

---

## 3. Running the Test Suite

### 3.1 Run all tests
```bash
cd apps/api
python -m pytest -q
```

**Expected result**: 195 passed, 0 failed (with 119 warnings about HMAC key length — pre-existing)

### 3.2 Run targeted Phase 4 tests
```bash
# Billing tests
python -m pytest tests/test_billing_api.py tests/test_billing_db.py -q

# Kill switch tests
python -m pytest tests/test_kill_switch.py -q

# Batch/rerun tests
python -m pytest tests/test_batches_db.py tests/test_batches_api.py -q
```

### 3.3 Known test environment caveats
- 10 tests may fail when run as part of the full suite due to pooled asyncpg connection
  sharing across the TestClient event loop. These pass when run in isolation.
- To eliminate the 10 failures, configure per-test `NullPool` engines (see
  `test_billing_db.py` and `test_kill_switch.py` for the pattern).
- The full suite takes ~2–3 minutes on a fresh run.

---

## 4. Development Workflow

### 4.1 Code structure (modules)
```
app/modules/
├── auth/        • F-AUTH: signup, login, session
├── users/       • User CRUD
├── resumes/     • F-RES: upload, parse, list
├── jobs/        • F-JOB: ingestion, search
├── batches/     • F-BATCH: create, pause, resume, retry, scheduled
├── applications/• F-APP: submit, followup, kill switch
├── billing/     • Phase 4: plans, subscriptions, invoices, quotas
├── billing/admin• Phase 4: admin plan/invoice/subscription CRUD
├── usage/       • Quota & budget enforcement
├── portals/     • Adapter allowlist, consent
├── matching/    • Job matching engine
├── generation/  • LLM generation pipeline
├── agents/      • Bounded matching agent
├── notifications/• SSE progress, events
├── admin/       • Admin endpoints
└── admin/       • RLS policies, audit
```

### 4.2 Adding a new feature
1. Define the Pydantic schema in `app/modules/<feature>/schemas.py`
2. Implement the service logic in `app/modules/<feature>/service.py`
3. Wire the router in `app/modules/<feature>/router.py`
4. Register the router in `app/main.py` (usually auto-done via `__init__.py`)
5. Add tests in `tests/` directory
6. Update `docs/FEATURES.md` and `docs/PHASES.md` if it's a phase milestone

### 4.3 Code style
- Ruff for linting: `python -m ruff check app modules tests`
- Black for formatting: `python -m black app modules tests`
- MyPy for type checking: `python -m mypy app --ignore-missing-imports`

---

## 5. Production Checklist

| Item | Status | Notes |
|------|--------|-------|
| Change `secret_key` from default | ⚠️ | Must be a strong random value |
| Set `BILLING_WEBHOOK_SECRET` | ⚠️ | Empty = 503 fail-closed webhook |
| Configure `vault_provider` for secrets | ⚠️ | Currently only `local_dev` is wired |
| Set `frontend_origin` in config | ⚠️ | Default: `http://localhost:5173` |
| Database backups | 📋 | Configure pg_dump / pgBackRest |
| Migrate to PgBouncer for connection pooling | 📋 | Set `pgbouncer_dsn` |
| Enable S3 bucket versioning / lifecycle | 📋 | MinIO policy settings |
| Feature flags review | ✅ | All Phase 4 flags assessed |
| Kill switch terminal behavior verified | ✅ | `AppStatus.killed` is terminal |
| Billing webhook idempotency tested | ✅ | 6 tests passing |
| Incremental rerun polish verified | ✅ | 2 failed → both generated |

---

## 6. Debugging & Common Issues

| Issue | Fix |
|-------|-----|
| `billing_webhook_secret` unset → 503 on webhook | Set `BILLING_WEBHOOK_SECRET` env var |
| `column applications.killed_at does not exist` | Run `phase4_002` migration to add `killed_at` column |
| `HMAC key is 23 bytes` warning | Set `secret_key` to >= 32 bytes in production |
| Tests fail with pooled asyncpg | Run individual test files in isolation; use `NullPool` |
| `BATCH_BUDGET_CEILING_EXCEEDED` 422 | Reduce `budget_ceiling` in `BatchOptions` or lower estimated cost |
| `CONSENT_REQUIRED` 409 on scheduled batch | User must grant auto-apply consent first |

---

## 7. API Highlights (Phase 4)

### Billing (`/api/v1/billing/...`)
- `GET /billing/me/quota` — User quota status
- `GET /billing/me/check-limit` — Check remaining quota/budget
- `GET /billing/me/invoices` — User invoices
- `GET /admin/billing/plans` — Admin: plan CRUD
- `POST /admin/billing/webhook` — Secret-guarded webhook receiver (503 if `BILLING_WEBHOOK_SECRET` unset)

### Kill Switch (`/api/v1/applications/{id}/kill`)
- `PATCH /api/v1/applications/{id}?status=killed` — Terminal transition
- `POST /api/v1/applications/{id}/kill` — Idempotent always-visible switch
- Followups blocked with `409 APPLICATION_KILLED`
- Preflight fails closed with `application_killed`

### Incremental Rerun (`/api/v1/batches/{batch_id}/...`)
- `POST /api/v1/batches/{batch_id}/retry-failed` — Heal only failed items
- `POST /api/v1/batches/{batch_id}/items/{item_id}/retry` — Single-item retry, reuses generation
- `POST /api/v1/batches/{batch_id}/items/{item_id}/retry` — Reuses successful generation.id if already generated

### F-APP-06 (Unattended scheduled apply) ✅
- `scheduled` flag in batch options for recurring execution
- `consent_required` flag — requires user consent before auto-apply
- `budget_ceiling` — hard cap that blocks batch start if exceeded
- Auto-pause when >= 60% of items fail

---
*Last generated: 2026-12-21*