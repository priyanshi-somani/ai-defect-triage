# Test Environment & Reproducibility Specification

**Course:** CISC 594 – Software Testing Principles & Techniques (Harrisburg University)  
**Project Name:** AI-Assisted Bug Triage & Defect Management System  
**Document Reference:** `docs/testing/test-environment.md`  
**Baseline Lock Snapshot:** [requirements-v2-lock.txt](requirements-v2-lock.txt)  
**V1 Verified Baseline:** `v1.0.0` (Commit `04d7746f3edb35707d6262de03435e5655bbd1e9`)  
**V2 Final Verification Date:** December 8, 2026 (Issue #39, `VERSION="2.0.0"`)

---

## 1. Host OS, Hardware & Runtime Versions

All values below were captured directly from the active `.venv` execution environment on December 8, 2026 (not inferred from `requirements.txt` minimum bounds).

| Component | Exact Observed Value | Capture Command / Source |
| :--- | :--- | :--- |
| **Operating System** | `Windows-11-10.0.26200-SP0` | `platform.platform()` |
| **CPU Architecture** | `AMD64` (64-bit) | `platform.machine()` |
| **Python Interpreter** | `3.13.1` (`tags/v3.13.1:0671451, Dec 3 2024, 19:06:28` `[MSC v.1942 64 bit (AMD64)]`) | `sys.version` |
| **pip** | `24.3.1` | `.\.venv\Scripts\pip.exe --version` |
| **SQLite Runtime** | `3.45.3` | `sqlite3.sqlite_version` |

---

## 2. Core Application & Test Dependency Versions

Exact versions installed in `.venv` (full `pip freeze` archived in [requirements-v2-lock.txt](requirements-v2-lock.txt)):

| Package | Exact Installed Version | Role |
| :--- | :---: | :--- |
| `fastapi` | `0.162.0` | ASGI web framework & OpenAPI gateway |
| `starlette` | `1.9.0` | Underlying ASGI toolkit / `TestClient` |
| `uvicorn` | `0.54.0` | ASGI server |
| `pydantic` | `2.14.1` | Schema & domain validation |
| `pydantic-settings` | `2.16.1` | Environment-backed settings (`backend/config.py`) |
| `pydantic_core` | `2.50.1` | Compiled validation core |
| `SQLAlchemy` | `2.1.6` | ORM, unit-of-work, optimistic locking (`version_id_col`) |
| `alembic` | `1.20.1` | Schema migration manager (`render_as_batch=True`) |
| `httpx` | `0.28.1` | HTTP client used by `TestClient` and optional live AI adapter |
| `bcrypt` | `5.0.0` | Password salting/hashing (work factor 12) |
| `passlib` | `1.7.4` | Password context helper |
| `python-jose` | `3.5.0` | JWT encoding/decoding (`HS256`) |
| `python-multipart` | `0.0.32` | Form/multipart parsing |
| `Jinja2` | `3.1.6` | Template engine dependency |
| `email-validator` | `2.3.0` | Email schema validation |
| `pytest` | `9.1.1` | Automated test runner |
| `pytest-cov` | `7.1.0` | Statement coverage plugin |
| `coverage` | `7.17.0` | Coverage engine |
| `anyio` | `4.15.1` | Async runtime used by `starlette.testclient` |

---

## 3. Database Configurations

### 3.1 Application Database Configuration
- **Connection URL:** `sqlite:///./data/defect_triage.db` (configurable via `DATABASE_URL` in `.env`)
- **Foreign Key Enforcement:** Registered via `@event.listens_for(engine, "connect")` in `backend/database.py` executing `PRAGMA foreign_keys=ON`.
- **SQLite Threading:** `connect_args={"check_same_thread": False}`.
- **Schema Migrations:** Managed by Alembic (`alembic/env.py`) with `render_as_batch=True` so SQLite `ALTER TABLE` operations execute safely via table batching.

### 3.2 Automated Test Database Configuration (`tests/conftest.py`)
- **Connection URL:** `sqlite:///:memory:` using `sqlalchemy.pool.StaticPool` and `check_same_thread=False`.
- **Foreign Key Enforcement:** Registered via `@event.listens_for(test_engine, "connect")` executing `PRAGMA foreign_keys=ON`.
- **Isolation:** Schema created once per test session (`Base.metadata.create_all`); each test runs inside an explicit SQLAlchemy connection transaction rolled back after test completion (`db_session` fixture). FastAPI's `get_db` dependency is overridden per test via `app.dependency_overrides[get_db]`.

---

## 4. Environment Setup & Execution Commands (Windows PowerShell)

### 4.1 Virtual Environment Recreation
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r docs\testing\requirements-v2-lock.txt
```
*(Or install minimum bounds from `requirements.txt` via `pip install -r requirements.txt`.)*

### 4.2 Database Migration Commands
```powershell
.\.venv\Scripts\alembic.exe upgrade head
# Rollback verification:
.\.venv\Scripts\alembic.exe downgrade -1
```

### 4.3 Run Application Server
```powershell
.\.venv\Scripts\uvicorn.exe backend.main:app --reload --host 127.0.0.1 --port 8000
```

### 4.4 Automated Test & Coverage Commands
```powershell
# Full test suite
.\.venv\Scripts\python.exe -m pytest

# Full test suite with module-level statement coverage
.\.venv\Scripts\python.exe -m pytest --cov=backend --cov-report=term-missing
```

---

## 5. Version 2 AI Provider Configuration

Version 2 introduces an abstract `AIProvider` boundary with strict fail-open defaults so Version 1 behavior is preserved when AI is disabled or unavailable:

| Environment Variable | Default | Description |
| :--- | :--- | :--- |
| `AI_ENABLED` | `false` | Master safety switch. Defaults to `false` for backward compatibility; V2 tests and live demonstrations explicitly set `AI_ENABLED=true`. |
| `AI_PROVIDER` | `mock` | Selects provider backend (`mock` for deterministic `MockAIProvider`, `gemini` for optional live `GeminiAIProvider`). |
| `GEMINI_MODEL` | *(env-configured)* | Configurable Gemini model identifier (never hardcoded into design assumptions; supplied via environment/config when using `AI_PROVIDER=gemini`). |
| `GEMINI_API_KEY` | *(unset / env-only)* | Secret API key read strictly from environment variables. **Never commit API keys to Git.** |
| `AI_TIMEOUT_SECONDS` | `5.0` | Timeout threshold enforced on external AI provider requests before graceful fail-open handling. |

### 5.1 Deterministic Offline Test Configuration (`MockAIProvider`)
All automated CI and regression tests execute deterministically offline with zero network calls or API keys by forcing `MockAIProvider` (and explicitly setting `AI_ENABLED=true` in V2 feature tests, or `AI_ENABLED=false` in isolation/disabled tests).

### 5.2 Optional Live Verification Configuration (`GeminiAIProvider`)
To run an optional live-provider demonstration locally without modifying code or committing secrets:
```powershell
$env:AI_ENABLED = "true"
$env:AI_PROVIDER = "gemini"
$env:GEMINI_MODEL = "<configured-model-id>"
$env:GEMINI_API_KEY = "<your-local-api-key>"
```
If `GEMINI_API_KEY` is not set or external access is unavailable, V2 system testing relies on `MockAIProvider` and documents that explicitly without fabricating live API evidence.
