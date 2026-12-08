# ============================================================
# Interview Agent Platform — Makefile
# One-command operations for the full stack
# ============================================================

.PHONY: dev build up down logs test db-setup init

# ── Development ──

## Start full stack (backend + frontend dev server)
dev:
	@echo "Starting backend..."
	cd backend && .venv/Scripts/python.exe main.py --reload &
	@echo "Starting frontend dev server..."
	cd frontend && npx vite --port 3000 &
	wait

## Start backend only
dev-backend:
	cd backend && .venv/Scripts/python.exe main.py --reload --host 0.0.0.0

## Start frontend dev server only
dev-frontend:
	cd frontend && npx vite --port 3000

## Run all backend tests
test:
	cd backend && .venv/Scripts/python.exe -m pytest tests/ -v

## Run billing tests only
test-billing:
	cd backend && .venv/Scripts/python.exe -m pytest tests/test_billing.py -v

## Build frontend (Vite production build)
build-frontend:
	cd frontend && npx vite build

## Build miniapp (H5 mode)
build-miniapp:
	cd miniapp && npx vite build

# ── Docker Production ──

## Build all Docker images
build:
	docker compose build

## Start full production stack
up:
	docker compose up -d

## Stop production stack
down:
	docker compose down

## View logs
logs:
	docker compose logs -f

## Rebuild and restart (after config/ code changes)
restart: build up

## Check health
health:
	@echo "Backend health:"
	@curl -s http://localhost/health || echo "(not running)"
	@echo ""
	@echo "Frontend:"
	@curl -s -o /dev/null -w "HTTP %{http_code}" http://localhost/h5/ || echo "(not running)"
	@echo ""

# ── Database ──

## Create pgvector extension (first-time setup only)
db-setup:
	docker compose exec postgres psql -U interview -c "CREATE EXTENSION IF NOT EXISTS vector;"

## Initialize knowledge base (embed all .md files)
kb-init:
	cd backend && .venv/Scripts/python.exe -m rag.index_builder --repo ./knowledge --backend pgvector

# ── Info ──

## Show current configuration summary
info:
	@echo "=== Interview Agent Platform ==="
	@echo "Backend:  http://localhost:8000"
	@echo "Frontend: http://localhost:3000 (dev) / http://localhost/h5/ (prod)"
	@echo ""
	@echo "=== Configuration ==="
	@grep -E '^[A-Z_]+=' backend/.env | head -20
	@echo ""
	@echo "=== WeChat Pay ==="
	@grep -c 'WXPAY_MCHID=.' backend/.env && echo "Configured ✓" || echo "Not configured (mock mode) ✗"
