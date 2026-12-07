# Version 1 GitHub Issue Backlog & Execution Plan

**Course:** CISC 594 – Software Testing Principles & Techniques (Harrisburg University)  
**Project Name:** AI-Assisted Bug Triage & Defect Management System  
**Document Reference:** `docs/v1-issue-backlog.md`  
**Version:** 1.8 (Synchronized through Issue #20 / PR #32 — Version 1.0 Baseline Complete)  

---

## 1. Overview & GitHub Issue Strategy

In accordance with course guidelines (§14), large monolithic tasks (e.g., "Build Version 1") are strictly prohibited. 

Because GitHub issues and pull requests share a single sequential numbering space, Pull Requests #1 through #8 occupy the initial repository sequence numbers. The formal Version 1 implementation issues are therefore numbered sequentially on GitHub from **#9 through #20**.

This document defines the 12 discrete, testable GitHub Issues that form the implementation roadmap for Version 1. Each issue is traced to functional requirements, quality risks, acceptance criteria, and verification test suites.

---

## 2. GitHub Issue Traceability Mapping

| GitHub Issue # | Issue Title | Planned / Executed Branch | Status |
| :---: | :--- | :--- | :---: |
| **#9** | Project Skeleton, Configuration & Test Harness Setup | `feature/1-project-skeleton` | **Completed (PR #8)** |
| **#10** | Implement User Authentication and RBAC Foundation | `feature/10-auth-and-rbac` | **Completed (PR #22)** |
| **#11** | Implement Defect Domain Model and Database Migrations | `feature/11-defect-domain-model` | **Completed (PR #23)** |
| **#12** | Implement Defect Creation and Input Validation | `feature/12-defect-creation` | **Completed (PR #24)** |
| **#13** | Implement Defect Updating and Reporter Edit Governance | `feature/13-defect-update` | **Completed (PR #25)** |
| **#14** | Implement Deterministic Defect Evidence Quality Validation | `feature/14-evidence-validation` | **Completed (PR #26)** |
| **#15** | Implement Defect Lifecycle State Machine | `feature/15-defect-lifecycle-fsm` | **Completed (PR #27)** |
| **#16** | Implement Assignment and Role-Based Authorization Enforcement | `feature/16-assignment-and-rbac` | **Completed (PR #28)** |
| **#17** | Implement Defect Search, Filtering, Sorting and Pagination | `feature/17-search-and-filtering` | **Completed (PR #29)** |
| **#18** | Implement Immutable Defect History and Audit Traceability | `feature/18-defect-history` | **Completed (PR #30)** |
| **#19** | Implement Optimistic Concurrency and Stale Update Protection | `feature/19-concurrency-protection` | **Completed (PR #31)** |
| **#20** | Execute Complete Version 1 System Testing and Baseline Verification | `test/20-v1-system-testing` | **Completed (PR #32)** |

---

## 3. Granular Issue Specifications

### Issue #9: Project Skeleton, Configuration & Test Harness Setup
- **Branch:** `feature/1-project-skeleton`
- **Status:** **Completed** (Merged into `main` via PR #8; Issue #9 closed retrospectively for SCM audit traceability)
- **Purpose:** Establish the foundational backend directory structure, FastAPI application gateway, dependency definitions (`requirements.txt`), SQLite database connection factory, and `pytest` execution framework.
- **Requirements Addressed:** `NFR-009`, `NFR-010`, `NFR-012`
- **Acceptance Criteria:**
  1. Backend runs locally (`uvicorn main:app`).
  2. Health check endpoint `GET /api/v1/health` returns `{"status": "healthy", "version": "1.0.0-dev"}` with HTTP 200.
  3. `pytest` runs cleanly and reports 100% passing tests (2 passed, 86% coverage).
- **Expected Tests:** `test_health_check.py`
- **Dependencies:** None

---

### Issue #10: Implement User Authentication and RBAC Foundation
- **Branch:** `feature/10-auth-and-rbac`
- **Status:** **Completed** (Merged into `main` via PR #22; Issue #10 closed)
- **Purpose:** Implement the `User` entity, password hashing (BCrypt), JWT token issuance/verification, and declarative RBAC dependency injection guards for `ROLE_REPORTER`, `ROLE_DEVELOPER`, `ROLE_QA_TRIAGE`, and `ROLE_ADMIN`.
- **Requirements Addressed:** `FR-031`, `NFR-001`, `NFR-002`, `NFR-003`
- **Risk Mitigated:** `RISK-V1-002`
- **Acceptance Criteria:**
  1. Endpoint `POST /api/v1/auth/register` creates user with salted password hash.
  2. Endpoint `POST /api/v1/auth/login` returns valid JWT access token.
  3. Secured routes reject unauthenticated requests with HTTP `401 Unauthorized`.
  4. Role mismatch triggers HTTP `403 Forbidden` with audit logging.
- **Executed Tests:** `TC-SEC-001`, `TC-SEC-002`, `TC-SEC-003`, `TC-AUTH-001`, `TC-AUTH-010` (15 automated tests)
- **Dependencies:** Issue #9

---

### Issue #11: Implement Defect Domain Model and Database Migrations
- **Branch:** `feature/11-defect-domain-model`
- **Status:** **Completed** (Merged into `main` via PR #23; Issue #11 closed)
- **Purpose:** Define the SQLAlchemy 2.0 `Defect` and `DefectHistory` ORM entities and generate initial Alembic migration scripts.
- **Requirements Addressed:** `FR-004`, `FR-005`, `NFR-004`, `NFR-005`, `NFR-012`
- **Acceptance Criteria:**
  1. Relational schema created with foreign keys linking `reporter_id` and `assignee_id` to `User.id`.
  2. Defect entity includes all 17 standard engineering fields plus `version` token initialized to `1`.
  3. Database migration executes and rolls back cleanly without data corruption.
- **Executed Tests:** `TC-SYS-003`, schema migration verification tests (`test_defect_model.py`, 9 tests)
- **Dependencies:** Issue #9, #10

---

### Issue #12: Implement Defect Creation and Input Validation
- **Branch:** `feature/12-defect-creation`
- **Status:** **Completed** (Merged into `main` via PR #24; Issue #12 closed)
- **Purpose:** Implement `POST /api/v1/defects` with Pydantic boundary validation for title, description, and enum domains (Severity, Priority).
- **Requirements Addressed:** `FR-001`, `FR-002`, `FR-003`, `FR-004`, `FR-005`, `FR-009`, `FR-010`
- **Acceptance Criteria:**
  1. Valid submission returns HTTP `201 Created` with unique Defect ID (e.g. `DEF-1001`) and initial status `Open`.
  2. Title < 10 or > 120 chars, or empty/whitespace, rejected with HTTP `422`.
  3. Description < 30 chars rejected with HTTP `422`.
  4. Invalid severity/priority enums rejected with HTTP `422`.
- **Executed Tests:** `TC-DEF-001` through `TC-DEF-006`, `TC-DEF-010` (`test_defect_creation.py`, 16 tests)
- **Dependencies:** Issue #11

---

### Issue #13: Implement Defect Updating and Reporter Edit Governance
- **Branch:** `feature/13-defect-update`
- **Status:** **Completed (PR #25)** (Implemented and verified; PR #25 opened targeting `main`)
- **Purpose:** Implement `PUT /api/v1/defects/{id}` allowing reporters to rectify their own defect reports while strictly in `Open` status.
- **Requirements Addressed:** `FR-006`, `FR-007`, `FR-008`
- **Risk Mitigated:** `RISK-V1-002`
- **Acceptance Criteria:**
  1. Author can update description, steps, and environment while status is `Open`.
  2. Non-author update attempt rejected with HTTP `403 Forbidden`.
  3. Author update attempt past `Open` status rejected with HTTP `403 Forbidden`.
  4. Successful update increments `version` token and logs audit deltas to `DefectHistory`.
- **Executed Tests:** `TC-DEF-007`, `TC-DEF-008`, `TC-DEF-009` (`test_defect_update.py`, 10 tests)
- **Dependencies:** Issue #12

---

### Issue #14: Implement Deterministic Defect Evidence Quality Validation
- **Branch:** `feature/14-evidence-validation`
- **Status:** **Completed (PR #26)** (Implemented and verified; PR #26 opened targeting `main`)
- **Purpose:** Implement `EvidenceValidationService` to enforce evidence thresholds before defects can transition to `Triaged`.
- **Requirements Addressed:** `FR-011` through `FR-016`
- **Risk Mitigated:** `RISK-V1-003`
- **Acceptance Criteria:**
  1. Validates: Steps to Reproduce &ge; 2 numbered steps and &ge; 20 chars; Expected and Actual results &ge; 10 chars and non-identical; Environment non-empty (specifies target OS, client/browser version, and deployment environment).
  2. Attempting to triage a defect lacking required evidence returns HTTP `422 Unprocessable Entity` containing an itemized error array.
  3. Defect remains in `Open` until all evidence rules pass.
- **Executed Tests:** `TC-EVID-001` through `TC-EVID-007` (`test_evidence_validation.py`, 25 tests)
- **Dependencies:** Issue #12, #13

---

### Issue #15: Implement Defect Lifecycle State Machine
- **Branch:** `feature/15-defect-lifecycle-fsm`
- **Status:** **Completed (PR #27)** (Implemented and verified; PR #27 opened targeting `main`)
- **Purpose:** Implement the finite-state machine transitions: `Open` &rarr; `Triaged` &rarr; `Assigned` &rarr; `In Progress` &rarr; `Fixed` &rarr; `Retest` &rarr; `Closed` (and `Reopened`).
- **Requirements Addressed:** `FR-021` through `FR-030`
- **Risk Mitigated:** `RISK-V1-001`, `RISK-V1-007`, `RISK-V1-008`
- **Acceptance Criteria:**
  1. Enforces all permitted transitions defined in `docs/defect-workflow.md`.
  2. Rejects illegal transitions (e.g. `Open` &rarr; `Closed`, `Fixed` &rarr; `Closed`) with HTTP `400 Bad Request`.
  3. Moving to `In Progress` requires non-null assignee.
  4. Moving to `Fixed` requires resolution notes, root cause, and fix reference.
  5. Retest failure increments `reopen_count` and moves to `Reopened`.
- **Executed Tests:** `TC-WF-001` through `TC-WF-012` (`test_defect_workflow.py`, 18 tests)
- **Dependencies:** Issue #14

---

### Issue #16: Implement Assignment and Role-Based Authorization Enforcement
- **Branch:** `feature/16-assignment-and-rbac`
- **Status:** **Completed (PR #28)** (Implemented and verified; PR #28 opened targeting `main`)
- **Purpose:** Enforce role-based boundaries on triage, assignment, progress, retesting, and defect closure.
- **Requirements Addressed:** `FR-032` through `FR-037`
- **Risk Mitigated:** `RISK-V1-002`, `RISK-V1-006`
- **Acceptance Criteria:**
  1. Only `ROLE_QA_TRIAGE` and `ROLE_ADMIN` can triage, change severity, change priority, close, or reopen.
  2. Developers can self-assign unassigned triaged defects, but cannot reassign others' defects.
  3. Strict Separation of Duties: Developer who marked defect `Fixed` cannot perform `Retest` or `Close` on that defect.
- **Executed Tests:** `TC-AUTH-001` through `TC-AUTH-010` (`test_defect_rbac.py`, 15 tests)
- **Dependencies:** Issue #15

---

### Issue #17: Implement Defect Search, Filtering, Sorting and Pagination
- **Branch:** `feature/17-search-and-filtering`
- **Status:** **Completed (PR #29)** (Implemented and verified; PR #29 opened targeting `main`)
- **Purpose:** Implement `GET /api/v1/defects` with query filtering, full-text substring search, sorting, and pagination.
- **Requirements Addressed:** `FR-041`, `FR-042`, `FR-043`, `FR-044`
- **Acceptance Criteria:**
  1. Search by exact ID and keyword substring in title/description.
  2. Filter by status, severity, priority, module, assignee, and reporter.
  3. Paginated responses with configurable page size (default 20, max 100).
  4. Sort by `created_at`, `updated_at`, `severity`, and `priority`.
- **Executed Tests:** `TC-SRCH-001` through `TC-SRCH-006` (`tests/test_defect_search.py`, 8 tests)
- **Dependencies:** Issue #12, #15

---

### Issue #18: Implement Immutable Defect History and Audit Traceability
- **Branch:** `feature/18-defect-history`
- **Status:** **Completed (PR #30)** (Implemented and verified; PR #30 opened targeting `main`)
- **Purpose:** Implement automatic audit logging of all state transitions, field mutations, and assignments to `DefectHistory`. Expose `GET /api/v1/defects/{id}/history`.
- **Requirements Addressed:** `FR-049`, `FR-050`, `FR-051`, `FR-052`
- **Risk Mitigated:** `RISK-V1-005`
- **Acceptance Criteria:**
  1. Every mutation automatically inserts an audit entry with user ID, timestamp, old value, and new value.
  2. Audit log endpoint returns chronological sequence.
  3. Audit records cannot be modified or deleted via API.
- **Executed Tests:** `TC-HIST-001` through `TC-HIST-005` (`tests/test_defect_history.py`, 8 tests)
- **Dependencies:** Issue #15, #16

---

### Issue #19: Implement Optimistic Concurrency and Stale Update Protection
- **Branch:** `feature/19-concurrency-protection`
- **Status:** **Completed (PR #31)** (Implemented and verified; PR #31 opened targeting `main`)
- **Purpose:** Integrate optimistic locking via SQLAlchemy `version_id_col` and reject concurrent stale mutations with HTTP `409 Conflict`.
- **Requirements Addressed:** `FR-056` through `FR-060`
- **Risk Mitigated:** `RISK-V1-004`
- **Acceptance Criteria:**
  1. Every update or status change verifies submitted `version` token matches database version.
  2. If version is stale, transaction aborts and returns HTTP `409 Conflict` containing the latest defect snapshot.
  3. Simulated race conditions guarantee 0% silent data overwrites.
- **Executed Tests:** `TC-CONC-001` through `TC-CONC-004` (`tests/test_defect_concurrency.py`, 8 automated tests including supplementary header/triage/transition checks)
- **Dependencies:** Issue #13, #15, #18

---

### Issue #20: Execute Complete Version 1 System Testing and Baseline Verification
- **Branch:** `test/20-v1-system-testing`
- **Status:** **Completed (PR #32)** (Executed and verified; PR #32 opened targeting `main`)
- **Purpose:** Execute the comprehensive Version 1 system test suite, verify all 61 planned Version 1 test cases, compile evidence into `docs/testing/v1-system-test-results.md`, and prepare release tag `v1.0.0`.
- **Requirements Addressed:** All V1 Functional and Non-Functional Requirements (`FR-001` through `FR-060`, `NFR-001` through `NFR-012`).
- **Risks Mitigated:** All Version 1 Risks (`RISK-V1-001` through `RISK-V1-008`).
- **Acceptance Criteria:**
  1. 100% of unit, integration, and system tests pass (61 planned test cases, 138 automated test executions).
  2. Statement coverage &ge; 85% (Achieved: **93%**).
  3. All system test results documented in [docs/testing/v1-system-test-results.md](testing/v1-system-test-results.md).
  4. Repository is ready for Git baseline tagging: **`v1.0.0`**.
- **Executed Tests:** Complete Master Test Suite (`TC-DEF`, `TC-EVID`, `TC-WF`, `TC-AUTH`, `TC-SRCH`, `TC-HIST`, `TC-CONC`, `TC-SEC`, `TC-SYS` — 138 automated tests)
- **Dependencies:** Issues #9 through #19
