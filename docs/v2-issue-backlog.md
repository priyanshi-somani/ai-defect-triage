# Version 2 GitHub Issue Backlog & Execution Plan

**Course:** CISC 594 – Software Testing Principles & Techniques (Harrisburg University)  
**Project Name:** AI-Assisted Bug Triage & Defect Management System  
**Document Reference:** `docs/v2-issue-backlog.md`  
**Version:** 2.0 (Completed — Issues #33 through #39)

---

## 1. Overview & GitHub Issue Strategy

Version 2 builds cleanly atop the tagged `v1.0.0` deterministic baseline (`138` passing tests, `93%` statement coverage) using the same disciplined SCM workflow (`docs/scm-plan.md`):

$$\text{GitHub Issue} \longrightarrow \text{Branch} \longrightarrow \text{Code + Tests} \longrightarrow \text{Regression Pass} \longrightarrow \text{PR} \longrightarrow \text{Review} \longrightarrow \text{Merge}$$

The seven formal Version 2 GitHub Issues are numbered **#33 through #39**.

---

## 2. Version 2 GitHub Issue Traceability Mapping

| GitHub Issue # | Issue Title | Branch | Status |
| :---: | :--- | :--- | :---: |
| **#33** | V2 Requirements, Test Planning, Environment Baseline and Traceability | `docs/33-v2-requirements-and-traceability` | **Completed (Merged)** |
| **#34** | V2 AI Data Models, Provider Abstraction and Migrations | `feature/34-v2-ai-models-and-provider` | **Completed (Merged)** |
| **#35** | V2 Duplicate Detection and Human Confirmation | `feature/35-v2-duplicate-detection` | **Completed (Merged)** |
| **#36** | V2 AI-Assisted Triage and Human Oversight | `feature/36-v2-advisory-triage-oversight` | **Completed (Merged)** |
| **#37** | V2 AI Guardrails, Privacy and Failure Recovery | `feature/37-v2-guardrails-privacy-resiliency` | **Completed (Merged)** |
| **#38** | V2 Evaluation Dataset and Metrics | `test/38-v2-evaluation-harness` | **Completed (Merged)** |
| **#39** | V2 System Testing, Regression Verification and `v2.0.0` Release | `test/39-v2-system-testing-and-release` | **Completed (Ready for PR & `v2.0.0` Tag)** |

---

## 3. Granular Issue Specifications

### Issue #33: V2 Requirements, Test Planning, Environment Baseline and Traceability
- **Branch:** `docs/33-v2-requirements-and-traceability`
- **Purpose:** Formalize V2 requirements (`FR-061`–`FR-085`, `NFR-013`–`NFR-018`), RBAC/architecture/test-plan/risk updates, exact environment lock & documentation, and row-level Requirements-to-Test Traceability Matrix covering all 61 planned V1 cases and all 35 planned V2 cases.
- **Requirements Addressed:** `FR-061`–`FR-085`, `NFR-013`–`NFR-018`, plus V1 traceability reconciliation (`FR-001`–`FR-060`, `NFR-001`–`NFR-012`)
- **Risks Addressed:** `RISK-V2-001`–`006` (mitigation planning)
- **Dependencies:** `v1.0.0` baseline
- **Acceptance Criteria:**
  1. `docs/testing/test-environment.md` and `docs/testing/requirements-v2-lock.txt` record exact observed versions.
  2. `docs/requirements.md`, `docs/roles-permissions.md`, `docs/architecture.md`, `docs/test-plan.md`, `docs/risk-register.md` reflect V2 scope and adjustments (`AI_ENABLED=false` default, configurable `GEMINI_MODEL`, official 61 V1 test case total with `TC-CONC-001`–`004`).
  3. `docs/testing/requirements-test-traceability.md` maps all 61 planned V1 cases with real evidence and all V2 cases as `Not Executed`.
  4. All 138 V1 tests pass.

---

### Issue #34: V2 AI Data Models, Provider Abstraction and Migrations
- **Branch:** `feature/34-v2-ai-models-and-provider`
- **Purpose:** Implement `AIRecommendation` and `DuplicateCandidate` ORM models, Alembic migration (`render_as_batch=True`), V2 config flags (`VERSION="2.0.0-dev"`, `AI_ENABLED=false`, `AI_PROVIDER="mock"`, configurable `GEMINI_MODEL`, env-only `GEMINI_API_KEY`, `AI_TIMEOUT_SECONDS`), and `AIProvider` abstraction (`MockAIProvider` + optional `GeminiAIProvider`).
- **Requirements Addressed:** `FR-062`, `FR-065`, `FR-067`, `FR-069`, `FR-074`, `FR-080`, `NFR-013`, `NFR-014`, `NFR-015`, `NFR-017`
- **Risks Addressed:** `RISK-V2-003`, `RISK-V2-005`
- **Dependencies:** Issue #33

---

### Issue #35: V2 Duplicate Detection and Human Confirmation
- **Branch:** `feature/35-v2-duplicate-detection`
- **Purpose:** Implement lightweight deterministic lexical similarity (normalized text, token overlap, TF-IDF cosine similarity, error-code overlap, module match), ranked candidate endpoints, and QA/Admin-only human duplicate confirmation with audit logging and strict no-auto-suppression guardrails.
- **Requirements Addressed:** `FR-061`–`FR-065`
- **Risks Addressed:** `RISK-V2-001`, `RISK-V2-002`
- **Test IDs:** `TC-AI-DUP-001`–`006`
- **Dependencies:** Issue #34

---

### Issue #36: V2 AI-Assisted Triage and Human Oversight
- **Branch:** `feature/36-v2-advisory-triage-oversight`
- **Purpose:** Implement `POST /api/v1/defects/{id}/ai-triage` (storing advisory severity/priority/module/summary/tags/confidence/provider/model separately in `AIRecommendation`) and `POST /api/v1/ai-recommendations/{id}/decision` (`ACCEPT` / `MODIFY` / `REJECT`) with RBAC, optimistic concurrency protection, `DefectHistory` audit logging, and telemetry.
- **Requirements Addressed:** `FR-066`–`FR-074`
- **Risks Addressed:** `RISK-V2-003`, `RISK-V1-004`
- **Test IDs:** `TC-AI-TRI-001`–`008`
- **Dependencies:** Issue #34, Issue #35

---

### Issue #37: V2 AI Guardrails, Privacy and Failure Recovery
- **Branch:** `feature/37-v2-guardrails-privacy-resiliency`
- **Purpose:** Implement `SanitizationService` (API keys, bearer tokens, passwords, internal/private URLs/IPs, email PII), strict Pydantic/enum output validation, timeout/exception fail-open handling, `AI_ENABLED=false` preservation, and refactored `TC-SYS-004` verifying V1 core service isolation.
- **Requirements Addressed:** `FR-075`–`FR-082`
- **Risks Addressed:** `RISK-V2-004`, `RISK-V2-005`, `RISK-V2-006`
- **Test IDs:** `TC-AI-GRD-001`–`006`, `TC-AI-PRIV-001`–`004`, refactored `TC-SYS-004`
- **Dependencies:** Issue #35, Issue #36

---

### Issue #38: V2 Evaluation Dataset and Metrics
- **Branch:** `test/38-v2-evaluation-harness`
- **Purpose:** Build a version-controlled labeled dataset (`tests/datasets/v2_eval_dataset.json`) covering obvious duplicates, obvious non-duplicates, near-duplicates, keyword-overlap traps, same-component unrelated defects, paraphrased duplicates, and triage labels, plus an automated evaluation harness computing actual TP, FP, TN, FN, Precision, Recall, F1, FPR, classification accuracy, and human override metrics.
- **Requirements Addressed:** `FR-083`–`FR-085`
- **Risks Addressed:** `RISK-V2-001`, `RISK-V2-002`, `RISK-V2-003`
- **Test IDs:** `TC-AI-EVAL-001`–`003`
- **Dependencies:** Issue #35, Issue #36, Issue #37

---

### Issue #39: V2 System Testing, Regression Verification and `v2.0.0` Release
- **Branch:** `test/39-v2-system-testing-and-release`
- **Purpose:** Implement and execute `TC-V2-SYS-001`–`008`, run the full V1 + V2 regression suite and coverage analysis (>= 85%), optionally record a live `GeminiAIProvider` test if `GEMINI_API_KEY` is configured (or honestly document deterministic mock verification), promote `settings.VERSION` to `"2.0.0"`, finalize `docs/testing/v2-system-test-results.md`, `requirements-test-traceability.md`, and `test-environment.md`, and tag `v2.0.0`.
- **Requirements Addressed:** All V1 + V2 Requirements (`FR-001`–`FR-085`, `NFR-001`–`NFR-018`)
- **Risks Addressed:** All V1 + V2 Risks
- **Test IDs:** `TC-V2-SYS-001`–`008` + full V1 regression suite
- **Dependencies:** Issues #33 through #38
