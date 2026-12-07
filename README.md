# NightShiftWatchMan — Autonomous SRE Incident Response Platform

NightShiftWatchMan watches running services, detects anomalies from health probes, Prometheus metrics, and structured logs, investigates root causes with bounded AI agents, generates minimal unified-diff patches, verifies them in isolated sandboxes, and either auto-ships high-confidence verified fixes (**3 AM Auto-Ship Mode**) or waits for human approval with an immutable audit trail.

---

## Run Locally (Fastest — Copy & Paste)

Open **3 terminals** from the repo root (or run in background):

### 1. Start Target Service (`orders-api` on `127.0.0.1:8001`)
```bash
cd sandbox/vulnerable-app && uv run --with-requirements requirements.txt uvicorn app.main:app --host 127.0.0.1 --port 8001
```

### 2. Start Backend API & Autonomous Watcher (`127.0.0.1:8000`)
```bash
cd backend && NIGHTSHIFT_ENV=development DATABASE_URL=sqlite:///./nightshift_local.db VULNERABLE_APP_URL=http://127.0.0.1:8001 NIGHTSHIFT_ADMIN_USER=sre-admin NIGHTSHIFT_ADMIN_PASSWORD='adminlog9' NIGHTSHIFT_SESSION_SECRET=local-dev-session-secret-0123456789abcdef uv run --with-requirements requirements.txt uvicorn main:app --host 127.0.0.1 --port 8000
```

### 3. Start SRE Command Center UI (`127.0.0.1:3000`)
```bash
cd apps/web && npm install && npm run build && mkdir -p .next/standalone/.next && cp -R .next/static .next/standalone/.next/static && HOSTNAME=127.0.0.1 PORT=3000 BACKEND_INTERNAL_URL=http://127.0.0.1:8000 node .next/standalone/server.js
```

### Open & Sign In
- **UI**: [http://127.0.0.1:3000](http://127.0.0.1:3000)
- **Username**: `sre-admin`
- **Password**: `adminlog9`

---

## Run with Docker Compose (Full Stack + PostgreSQL + Prometheus)

```bash
cp .env.example .env
docker build -t nightshift-test-runner:latest ./sandbox/test-runner
docker compose -f infrastructure/docker-compose.yml up --build
```

---

## Trigger a 3 AM Autonomous Incident (CLI)

With **3 AM Auto-Ship: ON** enabled in **Demo controls**:
```bash
curl -X POST http://127.0.0.1:8001/_fault/inject \
  -H "Content-Type: application/json" \
  -d '{"fault_type":"db_pool_exhaustion"}'
```

---

## Tests & Evaluation Benchmark

```bash
# Backend unit, security & end-to-end tests
cd backend && uv run --with-requirements requirements.txt pytest -v

# Vulnerable app core tests
cd sandbox/vulnerable-app && uv run --with-requirements requirements.txt pytest tests/test_core.py -v

# 10-scenario evaluation benchmark
cd evaluation && DATABASE_URL=sqlite:///./eval.db NIGHTSHIFT_SESSION_SECRET=eval-secret uv run --with-requirements ../backend/requirements.txt python benchmark.py

# Frontend typecheck & build
cd apps/web && npm run typecheck && npm run build
```

## Documentation

- [Architecture & State Machine](docs/ARCHITECTURE.md)
- [End-to-End Demo Guide](docs/DEMO_GUIDE.md)
- [Security Model](docs/SECURITY_MODEL.md)
- [Evaluation Methodology](docs/EVALUATION_METHODOLOGY.md)
