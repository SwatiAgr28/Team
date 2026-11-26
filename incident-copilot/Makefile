.PHONY: up down reset logs test smoke eval seed fmt lint help

help:
	@echo "Incident Copilot Makefile Targets:"
	@echo "  up     - Build and start all services in the background"
	@echo "  down   - Stop and remove running containers"
	@echo "  reset  - Stop containers and remove volumes (clean database/logs)"
	@echo "  logs   - Follow live container logs"
	@echo "  test   - Run backend test suite"
	@echo "  smoke  - Run end-to-end smoke verification test"
	@echo "  eval   - Run evaluation harness"
	@echo "  seed   - Seed healthy demo history"
	@echo "  fmt    - Format codebase"
	@echo "  lint   - Run linting and static checks"

up:
	docker compose up --build -d

down:
	docker compose down

reset:
	docker compose down -v

logs:
	docker compose logs -f

test:
	docker compose exec copilot pytest -v

smoke:
	./scripts/smoke_test.sh

eval:
	docker compose exec copilot python scripts/evaluate.py --mode quick

seed:
	docker compose exec copilot python scripts/seed_demo.py

fmt:
	@echo "Formatting codebase..."
	@which ruff >/dev/null 2>&1 && ruff format . || true

lint:
	@echo "Running linters..."
	@which ruff >/dev/null 2>&1 && ruff check . || true
