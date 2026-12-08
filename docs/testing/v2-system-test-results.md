# Master Version 2 System Test Results & Release Verification Report

**Course:** CISC 594 – Software Testing Principles & Techniques (Harrisburg University)  
**Project Name:** AI-Assisted Bug Triage & Defect Management System  
**Document Reference:** `docs/testing/v2-system-test-results.md`  
**Execution Date:** December 8, 2026  
**Branch:** `test/39-v2-system-testing-and-release`  
**Application Version:** `2.0.0`  
**Target Release Tag:** `v2.0.0` (to be created on `main` post-merge)  

---

## 1. Executive Summary & Verification Sign-Off

This document serves as the formal **Version 2 System Test Results & Release Verification Report** for the AI-Assisted Bug Triage & Defect Management System. It directly addresses Version 2 verification requirements (`FR-061`–`FR-085`, `NFR-013`–`NFR-018`) and full V1 + V2 regression compatibility atop the preserved `v1.0.0` deterministic baseline (`04d7746f3edb35707d6262de03435e5655bbd1e9`, `61/61` planned V1 cases, `138` original V1 automated tests).

- **Historical V1 Note Preserved:** Version 1's `NFR-008` 5,000-defect scale benchmark remains honestly recorded as `Not Executed (5k scale)` in [requirements-test-traceability.md](requirements-test-traceability.md) §2.9 and is not retroactively altered here.
- **Live Gemini Verification Statement:** Live Gemini provider verification was not executed because runtime credentials/model configuration were not fully provided (`GEMINI_MODEL` was unset). Automated Version 2 verification used the deterministic `MockAIProvider`.

---

## 2. Final Regression & Coverage Summary

Captured directly from final master regression execution (`.\.venv\Scripts\python.exe -m pytest --cov=backend --cov-report=term-missing`):

| Metric | Measured Result |
| :--- | :--- |
| **Original V1 Automated Tests** | `138` passed, `0` failed |
| **Version 2 Additions (Issues #34–#39)** | `58` passed (`13` #34 + `9` #35 + `10` #36 + `11` #37 + `7` #38 + `8` #39) |
| **Total Automated Tests** | **`196`** |
| **Passed / Failed / Skipped / Errors** | **`196 passed`**, `0 failed`, `0 skipped`, `0 errors` |
| **Warnings** | `1` (`StarletteDeprecationWarning` in `fastapi/testclient.py:1`) |
| **Statement Coverage (`pytest-cov`)** | **`94%`** (`2,559` total statements, `150` missed statements) |
| **Execution Time** | `231.16s (0:03:51)` |
| **`TC-SYS-004` (V1 Core Isolation)** | **PASSED** (`0` AI imports in V1 core, `0` AI calls during V1 lifecycle) |
| **Alembic Migration Verification (`NFR-017`)** | **PASSED** (`73aee0214046` <-> `219d2e8b41d9` reversible with `PRAGMA foreign_keys=ON`) |

### 2.1 Module-Level Statement Coverage (`pytest-cov` Output)

```text
Name                                              Stmts   Miss  Cover   Missing
-------------------------------------------------------------------------------
backend\__init__.py                                   0      0   100%
backend\ai\__init__.py                                6      0   100%
backend\ai\base.py                                   11      0   100%
backend\ai\exceptions.py                              5      0   100%
backend\ai\factory.py                                16      0   100%
backend\ai\gemini_provider.py                        78      9    88%   45, 90-91, 136-137, 142, 146-148
backend\ai\mock_provider.py                          47      0   100%
backend\api\__init__.py                               2      0   100%
backend\api\ai_triage.py                             23      0   100%
backend\api\auth.py                                  26      0   100%
backend\api\defects.py                               67      0   100%
backend\api\duplicates.py                            21      0   100%
backend\api\health.py                                 6      0   100%
backend\auth_deps.py                                 36      3    92%   47, 51, 54
backend\config.py                                    20      0   100%
backend\database.py                                  21      7    67%   20-22, 30-34
backend\main.py                                      23      0   100%
backend\models\__init__.py                            7      0   100%
backend\models\ai_recommendation.py                  32      0   100%
backend\models\defect.py                             35      0   100%
backend\models\duplicate_candidate.py                23      0   100%
backend\models\enums.py                              50      0   100%
backend\models\history.py                            22      0   100%
backend\models\user.py                               15      1    93%   22
backend\schemas\__init__.py                           8      0   100%
backend\schemas\ai.py                                93     13    86%   43, 52, 59, 62, 69, 72, 79, 81, 85, 88, 106, 108, 111
backend\schemas\ai_evaluation.py                    153      7    95%   100, 105, 109, 119, 122, 128, 131
backend\schemas\ai_triage.py                         84      5    94%   52, 54, 57, 64, 66
backend\schemas\auth.py                              10      0   100%
backend\schemas\defect.py                           247      8    97%   180, 194, 206, 218, 225, 231, 245, 323
backend\schemas\duplicate.py                         56      2    96%   95, 97
backend\schemas\user.py                              16      0   100%
backend\security.py                                  30      2    93%   26-27
backend\services\__init__.py                          9      0   100%
backend\services\ai_evaluation.py                   117      0   100%
backend\services\ai_triage_service.py               173      7    96%   151, 277, 354-355, 400-402
backend\services\auth_service.py                     32      0   100%
backend\services\defect_service.py                  248     26    90%   255-267, 423-429, 485-497, 580, 585, 597, 608, 633, 657-658
backend\services\duplicate_detection_service.py     246     17    93%   104, 140, 155, 165, 172, 268, 270, 272, 274, 276, 278, 282, 423-424, 485, 497, 542
backend\services\evidence_validation_service.py     145      0   100%
backend\services\sanitization_service.py             54      1    98%   84
backend\services\workflow_service.py                246     42    83%   110, 147-153, 163-170, 182, 196-202, 209-214, 231-237, 274-291, 315-321, 343-348, 385-391, 432-438, 542, 551, 554, 576, 581, 588, 681-693
-------------------------------------------------------------------------------
TOTAL                                              2559    150    94%
```

---

## 3. Summary of Evaluation, Guardrail & Privacy Results (Issues #35–#38)

### 3.1 Duplicate Detection Evaluation (`TC-AI-EVAL-001`, `AI_DUPLICATE_THRESHOLD = 0.35`)
Evaluated across 24 labeled pairs (`tests/datasets/v2_eval_dataset.json`, version `2.0.0-eval-v1`) via `DuplicateDetectionService.score_candidate_pair`:
- **Confusion Matrix:** `TP = 4`, `FP = 3`, `TN = 9`, `FN = 8`
- **Metrics:** `Precision = 0.5714`, `Recall = 0.3333`, `F1 = 0.4211`, `False Positive Rate = 0.2500`
- **False Positives:** `DUP-013` (`0.4331`), `DUP-014` (`0.4618`), `DUP-015` (`0.3758`)
- **False Negatives:** `DUP-009` (`0.2677`), `DUP-010` (`0.1707`), `DUP-011` (`0.2461`), `DUP-012` (`0.3152`), `DUP-021` (`0.1851`), `DUP-022` (`0.1573`), `DUP-023` (`0.1983`), `DUP-024` (`0.2062`)

### 3.2 Triage Baseline & Oversight Telemetry (`TC-AI-EVAL-002`, `TC-AI-EVAL-003`)
- **`MockAIProvider` (`deterministic-mock-v1`) across 16 cases:** `Severity Accuracy = 0.6250`, `Priority Accuracy = 0.6250`, `Module Accuracy = 1.0000`, `Exact Match Accuracy = 0.5625` (`7` mismatches).
- **Human Oversight (10 scripted examples; 9 decided, 1 pending):** `acceptance_rate = 0.4444`, `modification_rate = 0.3333`, `rejection_rate = 0.2222`, `override_rate = 0.5556`.
- **Honest Limitations:** Pure lexical TF-IDF/Jaccard similarity misses paraphrased/near-duplicate synonyms (`FN=8`) and can score keyword traps above threshold (`FP=3`); deterministic mock rules do not match human triage semantics across all edge cases. These empirical limitations directly justify mandatory human confirmation (`FR-063`–`FR-065`) and Accept/Modify/Reject oversight (`FR-070`–`FR-074`).

### 3.3 Guardrail & Privacy Verification (`TC-AI-GRD-001`–`006`, `TC-AI-PRIV-001`–`004`)
- Malformed JSON, extra fields, out-of-range confidence, and invalid `severity`/`priority` enums all rejected cleanly with HTTP `502` and `0` persisted recommendations.
- `AI_ENABLED=false` (default) returns HTTP `503` on AI triage while preserving 100% of V1 lifecycle workflows.
- `SanitizationService` redacts embedded URL credentials, Bearer/Authorization tokens, API keys, passwords, generic secrets, private/internal URLs, bare private IPv4 addresses, and email PII prior to `AIProvider.analyze_triage()`.

---

## 4. Detailed System Test Execution Records (`TC-V2-SYS-001` – `TC-V2-SYS-008`)

### 4.1 `TC-V2-SYS-001` — Duplicate Analysis + Human Confirmation

- **Test Case ID:** `TC-V2-SYS-001`
- **Requirements Covered:** `FR-061`, `FR-062`, `FR-063`, `FR-064`, `FR-065`
- **Risks Covered:** `RISK-V2-001`, `RISK-V2-002`
- **Objective:** Verify end-to-end deterministic duplicate analysis ranks candidates transparently without auto-suppression or defect mutation, enforces QA/Admin RBAC on decisions, and persists human confirmation/dismissal with `DefectHistory` audit entries.
- **Preconditions:** Authenticated `ROLE_REPORTER` (`v2sys001_rep`), `ROLE_DEVELOPER` (`v2sys001_dev`), and `ROLE_QA_TRIAGE` (`v2sys001_qa`) logged in via `POST /api/v1/auth/login` with JWT bearer headers; isolated transactional SQLite DB with `PRAGMA foreign_keys=ON`.
- **Test Data:** `existing_match` (`PaymentProcessing`, `HTTP 504 ERR_PAYMENT_TIMEOUT`, `Critical`/`P1-Immediate`), `unrelated` (`StaticUI`, copyright footer issue, `Trivial`/`P4-Low`), and `new_defect` (`PaymentProcessing`, `HTTP 504 ERR_PAYMENT_TIMEOUT`, `Critical`/`P1-Immediate`).
- **Detailed Steps, Expected Results, and Actual Results:**

| Step | Action | Expected Result | Actual Result |
| :---: | :--- | :--- | :--- |
| 1 | Reporter logs in and creates `existing_match`, `unrelated`, and `new_defect` via `POST /api/v1/defects`. | All 3 defects created (`201 Created`) with `status="Open"` and `version=1`. | Observed `201 Created` for all 3 defects; `status="Open"`, `version=1`. |
| 2 | Reporter triggers `POST /api/v1/defects/{new_defect_id}/duplicates/analyze`. | `200 OK`; `total_evaluated=2`, `candidates` ranked with `existing_match` at `rank=1`, `meets_threshold=True`, `confirmed_status="CANDIDATE"`, and `HTTP_504` in `shared_error_codes`; `unrelated` located by `candidate_defect_id` with `meets_threshold=False`. | Observed `200 OK`; `existing_match` ranked #1 (`meets_threshold=True`, `confirmed_status="CANDIDATE"`, `matching_module=True`, `"HTTP_504"` shared); `unrelated` candidate (`candidate_defect_id=unrelated.id`) had `meets_threshold=False`. |
| 3 | QA retrieves `GET /api/v1/defects/{new_defect_id}/duplicates` and `GET /api/v1/defects/{id}` for source and match. | Candidate ordering matches `analyze` output; zero auto-suppression; `existing_match` and `new_defect` remain unchanged (`status="Open"`, `version=1`). | Observed identical candidate ID order; both defects matched creation snapshots byte-for-byte (`Open`, `version=1`). |
| 4 | Reporter and Developer call `POST /api/v1/duplicates/{top_cand_id}/decision` with `CONFIRMED_DUPLICATE`. | Both unauthorized roles rejected with HTTP `403 Forbidden`. | Observed HTTP `403 Forbidden` for both `ROLE_REPORTER` and `ROLE_DEVELOPER`. |
| 5 | QA calls `POST /api/v1/duplicates/{top_cand_id}/decision` (`CONFIRMED_DUPLICATE`) and `{unrelated_cand_id}/decision` (`DISMISSED`). | `200 OK` on both; `confirmed_status`, `confirmed_by`, and `confirmed_at` persisted. | Observed `200 OK`; known match `CONFIRMED_DUPLICATE` with `confirmed_by=qa_user.id` and non-null `confirmed_at`; unrelated candidate `DISMISSED`. |
| 6 | Inspect `DuplicateCandidate` in DB, `GET /api/v1/defects/{new_defect_id}/history`, and `GET /api/v1/defects/{new_defect_id}`. | DB reflects `CONFIRMED_DUPLICATE`; history records `DUPLICATE_CONFIRMED` and `DUPLICATE_DISMISSED`; `Defect.status="Open"` and `Defect.version=1`. | Observed DB record updated, both audit actions present in history, and `new_defect` remained `Open` at `version=1`. |

- **Final Status:** **PASSED**
- **Automated / Manual:** Automated
- **Test File:** `tests/test_v2_system.py`
- **Exact Test Function:** `test_tc_v2_sys_001_duplicate_analysis_and_human_confirmation`
- **Evidence / Reference:** `tests/test_v2_system.py::test_tc_v2_sys_001_duplicate_analysis_and_human_confirmation`

---

### 4.2 `TC-V2-SYS-002` — Advisory AI Recommendation + Human `ACCEPT`

- **Test Case ID:** `TC-V2-SYS-002`
- **Requirements Covered:** `FR-066`, `FR-067`, `FR-068`, `FR-069`, `FR-070`, `FR-071`, `FR-074`
- **Risks Covered:** `RISK-V2-003`
- **Objective:** Verify AI triage creates an advisory `PENDING` recommendation without mutating the `Defect`, enforces OCC on `ACCEPT`, applies recommended fields upon `ACCEPT`, increments `Defect.version`, and logs `AI_RECOMMENDATION_ACCEPTED` without altering lifecycle `status`.
- **Preconditions:** `AI_ENABLED=True`, `AI_PROVIDER="mock"`; authenticated `ROLE_REPORTER` (`v2sys002_rep`) and `ROLE_QA_TRIAGE` (`v2sys002_qa`) via `/api/v1/auth/login`.
- **Test Data:** Defect in `PaymentProcessing` with initial `severity="Minor"`, `priority="P3-Medium"`, `HTTP 504` timeout description; stale token `version=99`, valid token `version=1`.
- **Detailed Steps, Expected Results, and Actual Results:**

| Step | Action | Expected Result | Actual Result |
| :---: | :--- | :--- | :--- |
| 1 | Reporter creates defect via `POST /api/v1/defects`. | `201 Created`; `severity="Minor"`, `priority="P3-Medium"`, `status="Open"`, `version=1`. | Observed `201 Created` (`Minor`, `P3-Medium`, `Open`, `version=1`). |
| 2 | QA triggers `POST /api/v1/defects/{id}/ai-triage`. | `201 Created`; `AIRecommendation` has `status="PENDING"`, `recommended_severity="Critical"`, `recommended_priority="P1-Immediate"`, `provider="mock"`, `model="deterministic-mock-v1"`. | Observed `201 Created` with `PENDING`, `Critical`, `P1-Immediate`, `PaymentProcessing`, `provider="mock"`, `model="deterministic-mock-v1"`. |
| 3 | QA fetches `GET /api/v1/defects/{id}` before any human decision. | Returned defect equals initial `before_defect` snapshot identically. | Observed exact equality with pre-triage snapshot (`Minor`, `P3-Medium`, `version=1`). |
| 4 | QA posts `ACCEPT` with stale `version=99` to `/api/v1/ai-recommendations/{rec_id}/decision`. | HTTP `409 Conflict`. | Observed HTTP `409 Conflict`. |
| 5 | QA posts `ACCEPT` with valid `version=1` and `decision_notes`. | `200 OK`; recommendation `ACCEPTED`; `Defect` updated to `Critical`/`P1-Immediate`, `version=2`, `status="Open"`. | Observed `200 OK`; `ACCEPTED`, `decided_by=qa_user.id`, `Defect` updated (`Critical`, `P1-Immediate`, `version=2`, `status="Open"`). |
| 6 | Verify DB `AIRecommendation` and `GET /api/v1/defects/{id}/history`. | DB row `ACCEPTED`; history contains `AI_RECOMMENDATION_ACCEPTED` and `UPDATED` entries for `severity` and `priority`. | Observed DB `ACCEPTED`; history contained `AI_RECOMMENDATION_ACCEPTED` and `UPDATED` deltas `{severity, priority}`. |

- **Final Status:** **PASSED**
- **Automated / Manual:** Automated
- **Test File:** `tests/test_v2_system.py`
- **Exact Test Function:** `test_tc_v2_sys_002_ai_triage_and_human_accept`
- **Evidence / Reference:** `tests/test_v2_system.py::test_tc_v2_sys_002_ai_triage_and_human_accept`

---

### 4.3 `TC-V2-SYS-003` — Advisory AI Recommendation + Human `MODIFY`

- **Test Case ID:** `TC-V2-SYS-003`
- **Requirements Covered:** `FR-070`, `FR-072`, `FR-074`, `FR-059`
- **Risks Covered:** `RISK-V2-003`
- **Objective:** Verify `MODIFY` enforces mandatory OCC token (`422` missing, `409` stale), applies human override values as authoritative on `Defect`, preserves original `recommended_*` fields alongside `decided_*`, and logs `AI_RECOMMENDATION_MODIFIED` plus actual field deltas.
- **Preconditions:** `AI_ENABLED=True`, `AI_PROVIDER="mock"`; authenticated Reporter (`v2sys003_rep`) and QA (`v2sys003_qa`).
- **Test Data:** Defect (`Minor`/`P1-Immediate`/`PaymentProcessing`); AI recommends `Critical`/`P1-Immediate`/`PaymentProcessing`; QA overrides `severity="Blocker"`, `module="CheckoutGateway"` using `If-Match: "1"` (leaving `priority="P1-Immediate"` unchanged).
- **Detailed Steps, Expected Results, and Actual Results:**

| Step | Action | Expected Result | Actual Result |
| :---: | :--- | :--- | :--- |
| 1 | Reporter creates defect and QA generates AI recommendation. | `201 Created` for both; recommendation `PENDING` (`Critical`, `P1-Immediate`, `PaymentProcessing`). | Observed `201 Created`; recommendation `PENDING`. |
| 2 | QA submits `MODIFY` with no `version`/`If-Match`, then with stale `If-Match: "99"`. | Missing token returns `422`; stale token returns `409` with `current_version=1`. | Observed `422` for missing token and `409` (`current_version=1`) for stale `If-Match: "99"`. |
| 3 | QA submits `MODIFY` with `severity="Blocker"`, `module="CheckoutGateway"`, `If-Match: "1"`. | `200 OK`; `Defect` updated to `Blocker`/`P1-Immediate`/`CheckoutGateway`, `version=2`, `status="Open"`; original `recommended_*` preserved and `decided_*` updated. | Observed `200 OK`; `recommended_*` retained (`Critical`/`P1-Immediate`/`PaymentProcessing`), `decided_*` & `Defect` set to `Blocker`/`P1-Immediate`/`CheckoutGateway` (`version=2`, `Open`). |
| 4 | Inspect `GET /api/v1/defects/{id}/history`. | Single `AI_RECOMMENDATION_MODIFIED` event with `MODIFIED(Blocker, P1-Immediate, CheckoutGateway)` and `UPDATED` deltas only for changed fields (`severity`, `module`), with no artificial `UPDATED` row for unchanged `priority`. | Observed single `AI_RECOMMENDATION_MODIFIED` event and exact `UPDATED` deltas (`Minor->Blocker`, `PaymentProcessing->CheckoutGateway`) with `priority` absent from `UPDATED` rows. |

- **Final Status:** **PASSED**
- **Automated / Manual:** Automated
- **Test File:** `tests/test_v2_system.py`
- **Exact Test Function:** `test_tc_v2_sys_003_ai_triage_and_human_modify`
- **Evidence / Reference:** `tests/test_v2_system.py::test_tc_v2_sys_003_ai_triage_and_human_modify`

---

### 4.4 `TC-V2-SYS-004` — Advisory AI Recommendation + Human `REJECT`

- **Test Case ID:** `TC-V2-SYS-004`
- **Requirements Covered:** `FR-069`, `FR-070`, `FR-073`, `FR-074`
- **Risks Covered:** `RISK-V2-003`
- **Objective:** Verify `REJECT` requires no Defect OCC token, leaves `Defect` and `version` unmodified, blocks double decisions (`409`), records `AI_RECOMMENDATION_REJECTED` audit history, and updates `/api/v1/ai/telemetry`.
- **Preconditions:** `AI_ENABLED=True`, `AI_PROVIDER="mock"`; authenticated Reporter (`v2sys004_rep`) and QA (`v2sys004_qa`).
- **Test Data:** Defect (`Minor`/`P3-Medium`/`PaymentProcessing`, `version=1`) and baseline telemetry snapshot prior to decision.
- **Detailed Steps, Expected Results, and Actual Results:**

| Step | Action | Expected Result | Actual Result |
| :---: | :--- | :--- | :--- |
| 1 | Reporter creates defect; QA queries `/api/v1/ai/telemetry` and generates `PENDING` AI recommendation. | `201 Created`; baseline telemetry captured. | Observed `201 Created` and baseline telemetry retrieved. |
| 2 | QA posts `REJECT` with `decision_notes` (no `version` token) to `/api/v1/ai-recommendations/{rec_id}/decision`. | `200 OK`; `status="REJECTED"`, `decided_severity/priority/module` all `None`; returned `defect` equals `before_defect` (`version=1`). | Observed `200 OK`; `REJECTED` with null `decided_*` fields and byte-for-byte identical `Defect` (`version=1`). |
| 3 | QA re-submits `ACCEPT` on the already-rejected recommendation. | HTTP `409 Conflict` (double-decision guard). | Observed HTTP `409 Conflict`. |
| 4 | Inspect `GET /api/v1/defects/{id}/history` and `GET /api/v1/ai/telemetry`. | History contains `AI_RECOMMENDATION_REJECTED`; telemetry `rejected_count` and `decided_count` incremented by 1 with `rejection_rate > 0` and `override_rate > 0`. | Observed `AI_RECOMMENDATION_REJECTED` in history and telemetry incremented (`rejected_count +1`, `decided_count +1`, `rejection_rate > 0`, `override_rate > 0`). |

- **Final Status:** **PASSED**
- **Automated / Manual:** Automated
- **Test File:** `tests/test_v2_system.py`
- **Exact Test Function:** `test_tc_v2_sys_004_ai_triage_and_human_reject`
- **Evidence / Reference:** `tests/test_v2_system.py::test_tc_v2_sys_004_ai_triage_and_human_reject`

---

### 4.5 `TC-V2-SYS-005` — Malformed / Invalid Provider Output Recovery

- **Test Case ID:** `TC-V2-SYS-005`
- **Requirements Covered:** `FR-075`, `FR-076`
- **Risks Covered:** `RISK-V2-004`
- **Objective:** Verify fault-injected malformed JSON, invalid enum values, and out-of-range confidence outputs fail cleanly with HTTP `502`, persist zero `AIRecommendation` rows, preserve `Defect` integrity, and keep subsequent V1 operations functional.
- **Preconditions:** Authenticated Reporter (`v2sys005_rep`) and QA (`v2sys005_qa`); `get_ai_provider` monkeypatched to `_FaultProvider`.
- **Test Data:** Three invalid outputs: `"{not-valid-json"`, `severity="Fatal"`, and `confidence=1.75`.
- **Detailed Steps, Expected Results, and Actual Results:**

| Step | Action | Expected Result | Actual Result |
| :---: | :--- | :--- | :--- |
| 1 | Reporter creates defect (`version=1`). | `201 Created`. | Observed `201 Created`. |
| 2 | QA triggers `POST /api/v1/defects/{id}/ai-triage` against each of the 3 malformed outputs from `_FaultProvider`. | Every call returns controlled HTTP `502 Bad Gateway`. | Observed HTTP `502` across all 3 malformed/invalid outputs. |
| 3 | Query `GET /api/v1/defects/{id}/ai-recommendations`, DB `AIRecommendation`, and `GET /api/v1/defects/{id}`. | `0` persisted recommendations; `Defect` identical to initial snapshot (`version=1`). | Observed `[]` from API, `0` rows in DB, and unchanged `Defect` (`version=1`). |
| 4 | QA executes V1 `PUT /api/v1/defects/{id}` (`severity="Critical"`, `version=1`) and `POST /api/v1/defects/{id}/triage` (`version=2`). | `PUT` succeeds (`200 OK`, `version=2`); `triage` succeeds (`200 OK`, `status="Triaged"`, `version=3`). | Observed `PUT` `200 OK` (`version=2`) and `triage` `200 OK` (`Triaged`, `version=3`). |

- **Final Status:** **PASSED**
- **Automated / Manual:** Automated
- **Test File:** `tests/test_v2_system.py`
- **Exact Test Function:** `test_tc_v2_sys_005_malformed_ai_output_recovery`
- **Evidence / Reference:** `tests/test_v2_system.py::test_tc_v2_sys_005_malformed_ai_output_recovery`

---

### 4.6 `TC-V2-SYS-006` — Provider Timeout / Outage + Full V1 Recovery

- **Test Case ID:** `TC-V2-SYS-006`
- **Requirements Covered:** `FR-080`, `FR-081`, `FR-082`
- **Risks Covered:** `RISK-V2-005`
- **Objective:** Verify AI provider timeouts and transport outages fail cleanly without corrupting state, and that a complete end-to-end V1 manual lifecycle (`create -> validate-evidence -> triage -> assign -> start-progress -> resolve -> retest -> close`) executes seamlessly while AI remains unavailable.
- **Preconditions:** Authenticated Reporter (`v2sys006_rep`), QA (`v2sys006_qa`), and Developer (`v2sys006_dev`); `get_ai_provider` monkeypatched to raise `AIProviderTimeoutError` and `httpx.ConnectError`.
- **Test Data:** Standard valid `PaymentProcessing` defect; resolution (`root_cause`, `resolution_notes`, `fix_reference`) and closure `verification_notes`.
- **Detailed Steps, Expected Results, and Actual Results:**

| Step | Action | Expected Result | Actual Result |
| :---: | :--- | :--- | :--- |
| 1 | Reporter creates defect (`Open`, `version=1`). | `201 Created`. | Observed `201 Created`. |
| 2 | QA triggers `POST .../ai-triage` while `_FaultProvider` raises `AIProviderTimeoutError`, then `httpx.ConnectError`. | HTTP `504` on timeout; HTTP `502` on connection error; `0` recommendations stored; `Defect` unchanged. | Observed `504` on timeout, `502` on connect error, `[]` recommendations, and unchanged `Defect` (`Open`, `version=1`). |
| 3 | While AI outage persists, QA calls `GET .../validate-evidence` and `POST .../triage` (`version=1`). | `validate-evidence` `200` (`is_valid=True`); `triage` `200` (`Triaged`, `version=2`). | Observed `is_valid=True` and transition to `Triaged` (`version=2`). |
| 4 | QA assigns to Developer (`POST .../assign`, `version=2`); Developer runs `POST .../start-progress` and `POST .../resolve` (`version=4`). | `Assigned` (`version=3`), `In Progress` (`version=4`), `Fixed` (`version=5`). | Observed `Assigned` (`v3`) -> `In Progress` (`v4`) -> `Fixed` (`v5`). |
| 5 | QA runs `POST .../retest` and `POST .../close` (`version=6`); inspect `GET .../history`. | `Retest` (`version=6`) -> `Closed` (`version=7`); complete unbroken history (`>= 7` entries). | Observed `Retest` (`v6`) -> `Closed` (`v7`) with full audit trail ending at `Closed`. |

- **Final Status:** **PASSED**
- **Automated / Manual:** Automated
- **Test File:** `tests/test_v2_system.py`
- **Exact Test Function:** `test_tc_v2_sys_006_ai_outage_v1_manual_workflow_resiliency`
- **Evidence / Reference:** `tests/test_v2_system.py::test_tc_v2_sys_006_ai_outage_v1_manual_workflow_resiliency`

---

### 4.7 `TC-V2-SYS-007` — Privacy Sanitization End-to-End with Spy Provider

- **Test Case ID:** `TC-V2-SYS-007`
- **Requirements Covered:** `FR-078`, `FR-079`
- **Risks Covered:** `RISK-V2-006`
- **Objective:** Verify synthetic API keys, Bearer tokens, passwords, internal/private URLs, private IPv4 addresses, and email PII are redacted before reaching `AIProvider`, only counts/categories are persisted in `sanitized_payload_meta`, and original `Defect` text remains intact in the DB.
- **Preconditions:** Authenticated Reporter (`v2sys007_rep`) and QA (`v2sys007_qa`); `get_ai_provider` monkeypatched to `_SpyProvider`.
- **Test Data:** Synthetic non-real secrets: `sk-synthSystemKey9876543210`, `eyJhbGciOiJIUzI1NiJ9.synthSysPayload.synthSysSig`, `SynthSystemPassword99!`, `http://10.0.1.5:8080/internal/checkout`, `192.168.10.25`, `qa.ops.synth@example.com`.
- **Detailed Steps, Expected Results, and Actual Results:**

| Step | Action | Expected Result | Actual Result |
| :---: | :--- | :--- | :--- |
| 1 | Reporter creates defect containing all 6 synthetic sensitive categories across title, description, steps, and actual result. | `201 Created`. | Observed `201 Created`. |
| 2 | QA calls `POST /api/v1/defects/{id}/ai-triage` routed to `_SpyProvider`. | `201 Created`; spy captures exactly 1 `AITriageInput`. | Observed `201 Created`; `_SpyProvider.captured_payloads` length = `1`. |
| 3 | Inspect captured `AITriageInput` fields on spy provider. | Zero raw synthetic secrets present; `[REDACTED_API_KEY]`, `[REDACTED_TOKEN]`, `[REDACTED_PASSWORD]`, `[REDACTED_INTERNAL_URL]`, `[REDACTED_PRIVATE_IP]`, `[REDACTED_EMAIL]` present. | Observed zero raw secret substrings across all captured fields and all 6 redaction markers present. |
| 4 | Inspect `sanitized_payload_meta`, `recommended_summary`, `raw_response_meta`, and DB `Defect`. | Metadata contains `sanitized=True`, `total_redactions >= 7`, counts per category, and zero raw secrets; DB `Defect` retains original text (`version=1`). | Observed `total_redactions >= 7` with all 6 categories counted, zero raw secrets in AI metadata, and original DB `Defect` intact (`version=1`). |

- **Final Status:** **PASSED**
- **Automated / Manual:** Automated
- **Test File:** `tests/test_v2_system.py`
- **Exact Test Function:** `test_tc_v2_sys_007_end_to_end_privacy_sanitization`
- **Evidence / Reference:** `tests/test_v2_system.py::test_tc_v2_sys_007_end_to_end_privacy_sanitization`

---

### 4.8 `TC-V2-SYS-008` — Final V1 + V2 Release & Regression Verification

- **Test Case ID:** `TC-V2-SYS-008`
- **Requirements Covered:** `NFR-015`, `NFR-016`, `NFR-017`, `NFR-018`
- **Risks Covered:** All V1 & V2 Risks
- **Objective:** Verify `v2.0.0` release invariants in-process (version `2.0.0`, safe AI defaults, Alembic head `219d2e8b41d9` -> down `73aee0214046`, required release artifacts present, V1 architectural isolation, deterministic evaluation harness) alongside the external full master regression suite.
- **Preconditions:** `VERSION="2.0.0"` promoted in `backend/config.py`; all release artifacts present on branch `test/39-v2-system-testing-and-release`.
- **Test Data:** Repository configuration, `alembic.ini` script directory, `requirements.txt`, V1 core modules, and `tests/datasets/v2_eval_dataset.json`.
- **Detailed Steps, Expected Results, and Actual Results:**

| Step | Action | Expected Result | Actual Result |
| :---: | :--- | :--- | :--- |
| 1 | Verify clean `Settings(_env_file=None)` defaults, `settings.VERSION == "2.0.0"`, and `GET /api/v1/health`. | `VERSION="2.0.0"`, `AI_ENABLED=False`, `AI_PROVIDER="mock"`, `AI_DUPLICATE_THRESHOLD=0.35`, `AI_DUPLICATE_TOP_N=5`; `/health` returns `version="2.0.0"`. | Observed `clean_defaults.VERSION == "2.0.0"`, `AI_ENABLED is False`, `AI_PROVIDER == "mock"`, `GEMINI_API_KEY is None`, and `/api/v1/health` returned HTTP `200` with `version="2.0.0"`. |
| 2 | Verify `Base.metadata.tables` and Alembic `ScriptDirectory` revision chain. | All 5 V1+V2 tables present; head `219d2e8b41d9` has `down_revision="73aee0214046"`. | Observed all 5 tables registered on `Base.metadata`; `ScriptDirectory.get_current_head() == "219d2e8b41d9"` with `down_revision == "73aee0214046"`. |
| 3 | Verify existence and non-empty size of all 8 release/traceability/environment/dataset artifacts. | All 8 files exist with size > 0 bytes. | Observed all 8 required documentation and dataset artifacts present and non-empty. |
| 4 | Audit `requirements.txt` and AST imports of 7 V1 core modules; run `AIEvaluationService.run_evaluation()`. | Zero external AI SDKs, zero V2 AI imports in V1 core, and eval returns `(24, 16, 10)`. | Observed `0` external AI SDKs, `0` V2 AI imports in V1 core modules, and deterministic evaluation totals `(24, 16, 10)`. |
| 5 | Execute external master regression: `.\.venv\Scripts\python.exe -m pytest --cov=backend --cov-report=term-missing`. | 100% pass rate (`0` failed/skipped/errors), statement coverage >= 85%. | Observed `196 passed, 0 failed, 0 skipped, 0 errors, 1 warning in 231.16s (0:03:51)` with `94%` statement coverage (`2,559` stmts, `150` missed). |

- **Final Status:** **PASSED**
- **Automated / Manual:** Automated (`TC-V2-SYS-008` + external master regression)
- **Test File:** `tests/test_v2_system.py`
- **Exact Test Function:** `test_tc_v2_sys_008_full_v1_v2_regression_verification`
- **Evidence / Reference:** `tests/test_v2_system.py::test_tc_v2_sys_008_full_v1_v2_regression_verification` + `pytest --cov=backend --cov-report=term-missing`

---

## 5. Optional Live Gemini Provider Verification

Live Gemini provider verification was not executed because runtime credentials/model configuration were not fully provided (`GEMINI_MODEL` was unset). Automated Version 2 verification used the deterministic `MockAIProvider`.

---

## 6. Version 2 Release Gate Sign-Off

All acceptance criteria for **Issue #39** and the **Version 2.0.0** release are verified on `test/39-v2-system-testing-and-release`:
1. All **61 / 61** planned V1 test cases (`138` original V1 tests) and all **35 / 35** planned V2 test cases (`58` V2 tests across Issues #34–#39) passed (`196 / 196` total, `0` failures).
2. Statement coverage reached **`94%`** (`2,559` statements, `150` missed), exceeding the `>= 85%` threshold (`NFR-016`).
3. Traceability (`docs/testing/requirements-test-traceability.md`), risk register (`docs/risk-register.md`), environment lock/spec (`docs/testing/test-environment.md`, `docs/testing/requirements-v2-lock.txt`), and issue backlog (`docs/v2-issue-backlog.md`) are fully synchronized.
4. Branch is ready for PR merge to `main`, post-merge `main` release-gate confirmation, and annotated tagging (`v2.0.0`).
