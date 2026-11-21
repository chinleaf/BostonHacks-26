-include .env
export

# Windows venvs put executables in Scripts/, everything else in bin/.
ifeq ($(OS),Windows_NT)
VENV_BIN := .venv/Scripts
PYTHON ?= python
else
VENV_BIN := .venv/bin
PYTHON ?= python3.12
endif

PY := backend/$(VENV_BIN)/python
IOS_DEST ?= platform=iOS Simulator,name=iPhone 16

.PHONY: install db-up db-reset migrate test test-A test-B test-C test-D ownership run-api run-logger

install:
	$(PYTHON) -m venv backend/.venv
	$(PY) -m pip install --upgrade pip
	$(PY) -m pip install -e backend

db-up:
	docker compose up -d --wait db

db-reset:
	docker compose down -v
	"$(MAKE)" db-up

migrate:
	$(PY) scripts/migrate.py

test:
	cd backend && $(VENV_BIN)/pytest

test-A:
	cd backend && $(VENV_BIN)/pytest tests/feed tests/rarity tests/core

test-B:
	cd backend && $(VENV_BIN)/pytest tests/auth tests/catch tests/core

test-D:
	cd backend && $(VENV_BIN)/pytest tests/read tests/core

test-C:
	cd backend && $(VENV_BIN)/pytest tests/core
	xcodebuild test -project ios/TDex.xcodeproj -scheme TDex -destination "$(IOS_DEST)"

ownership:
	$(PY) scripts/check_ownership.py

run-api:
	cd backend && $(VENV_BIN)/uvicorn app.main:app --host 0.0.0.0 --port 8000

run-logger:
	cd backend && $(VENV_BIN)/python -m app.feed.run
