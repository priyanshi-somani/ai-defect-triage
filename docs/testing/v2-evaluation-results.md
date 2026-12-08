# Version 2 Empirical AI Evaluation Report

**Course:** CISC 594 – Software Testing Principles & Techniques (Harrisburg University)  
**Project Name:** AI-Assisted Bug Triage & Defect Management System  
**Document Reference:** `docs/testing/v2-evaluation-results.md`  
**Dataset Reference:** `tests/datasets/v2_eval_dataset.json` (`2.0.0-eval-v1`)  
**Requirements Addressed:** `FR-083`, `FR-084`, `FR-085`, `RISK-V2-001`, `RISK-V2-002`, `RISK-V2-003`  
**Test Cases Executed:** `TC-AI-EVAL-001`, `TC-AI-EVAL-002`, `TC-AI-EVAL-003` (`tests/test_ai_evaluation.py`)

---

## 1. Evaluation Purpose

This report records the offline, deterministic empirical evaluation of Version 2 decision-support components against a manually labeled project-scale reference dataset (`tests/datasets/v2_eval_dataset.json`). In accordance with `FR-083`–`FR-085`, the evaluation measures actual classification metrics and documents algorithmic limitations objectively rather than tuning thresholds or crafting trivial inputs to inflate scores.

---

## 2. Dataset Description

The version-controlled dataset (`2.0.0-eval-v1`) contains **28 manually labeled defects** (`EVAL-001` through `EVAL-028`) across 8 engineering modules (`PaymentProcessing`, `Authentication`, `DatabasePool`, `SearchEngine`, `UserProfile`, `Reporting`, `NotificationService`, `APIGateway`), structured as follows:

- **24 Labeled Duplicate Pairs (`12` positive, `12` negative):**
  - **Obvious duplicate pairs (`4` positive):** `DUP-001`–`DUP-004` (high lexical overlap, matching module, shared error codes)
  - **Obvious non-duplicate pairs (`4` negative):** `DUP-005`–`DUP-008` (disjoint modules and symptoms)
  - **Difficult near-duplicates (`4` positive):** `DUP-009`–`DUP-012` (same root cause with partial wording overlap or missing error codes)
  - **Keyword / error-code traps (`4` negative):** `DUP-013`–`DUP-016` (shared surface keywords or error codes such as `HTTP 504`, `HTTP 401`, `SQLSTATE_23505`, `%` for genuinely different root causes)
  - **Same module, unrelated issue (`4` negative):** `DUP-017`–`DUP-020` (unrelated bugs inside the same module)
  - **Paraphrased duplicates (`4` positive):** `DUP-021`–`DUP-024` (same root cause expressed with synonyms and low surface token overlap)
- **16 Triage Ground-Truth Cases (`TRI-001`–`TRI-016`):** Manually labeled `expected_severity`, `expected_priority`, and `expected_module` spanning all 5 `DefectSeverity` levels (`Blocker`, `Critical`, `Major`, `Minor`, `Trivial`) and all 4 `DefectPriority` levels (`P1-Immediate` through `P4-Low`).
- **10 Scripted Human Oversight Decisions (`OVR-001`–`OVR-010`):** `4` `ACCEPT`, `3` `MODIFY`, `2` `REJECT`, and `1` `PENDING`.

All ground-truth labels were authored independently of `DuplicateDetectionService` scores and `MockAIProvider` outputs.

---

## 3. Duplicate Detection Results

Evaluated via `AIEvaluationService.evaluate_duplicates()` invoking production `DuplicateDetectionService.score_candidate_pair(...)` at the unmodified configured production threshold **`AI_DUPLICATE_THRESHOLD = 0.35`** (weighted heuristic: `0.50` title-weighted TF-IDF cosine, `0.25` token Jaccard, `0.15` conservative error-code overlap with no-code renormalization, `0.10` exact module match).

### 3.1 Per-Category Breakdown (`24` Pairs)

| Category | Ground Truth | Total | TP | FP | TN | FN |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `obvious_duplicate` | Duplicate (`True`) | 4 | 4 | 0 | 0 | 0 |
| `near_duplicate` | Duplicate (`True`) | 4 | 0 | 0 | 0 | 4 |
| `paraphrased_duplicate` | Duplicate (`True`) | 4 | 0 | 0 | 0 | 4 |
| `obvious_non_duplicate` | Non-duplicate (`False`) | 4 | 0 | 0 | 4 | 0 |
| `same_module_unrelated` | Non-duplicate (`False`) | 4 | 0 | 0 | 4 | 0 |
| `keyword_trap` | Non-duplicate (`False`) | 4 | 0 | 3 | 1 | 0 |
| **Total** | — | **24** | **4** | **3** | **9** | **8** |

---

## 4. Confusion Matrix (`AI_DUPLICATE_THRESHOLD = 0.35`)

| | Predicted Duplicate (`score >= 0.35`) | Predicted Non-Duplicate (`score < 0.35`) |
| :--- | :---: | :---: |
| **Actual Duplicate (`is_duplicate = True`)** | **TP = 4** | **FN = 8** |
| **Actual Non-Duplicate (`is_duplicate = False`)** | **FP = 3** | **TN = 9** |

---

## 5. Precision / Recall / F1 / FPR

| Metric | Formula | Measured Value |
| :--- | :--- | :---: |
| **Precision** | `TP / (TP + FP) = 4 / 7` | **0.5714** (`57.14%`) |
| **Recall** | `TP / (TP + FN) = 4 / 12` | **0.3333** (`33.33%`) |
| **F1 Score** | `2 * Precision * Recall / (Precision + Recall)` | **0.4211** |
| **False Positive Rate (FPR)** | `FP / (FP + TN) = 3 / 12` | **0.2500** (`25.00%`) |

At the configured threshold of `0.35`, the deterministic lexical detector achieved `0.5714` precision, `0.3333` recall, `0.4211` F1, and `0.2500` FPR across the 24-pair reference set.

---

## 6. Itemized False Positives (`FP = 3`)

| Pair ID | Source → Candidate | Category | Score | Threshold | Component Signals | Why Misclassified |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| **DUP-013** | `EVAL-001` → `EVAL-021` | `keyword_trap` | `0.4331` | `0.35` | `tfidf=0.3224`, `jaccard=0.0877`, `err_code=1.0`, `module=1.0` | Shared `HTTP_504` and `ERR_PAYMENT_TIMEOUT` in `PaymentProcessing`, though `EVAL-021` is an async refund JWKS fetch failure rather than synchronous card checkout. |
| **DUP-014** | `EVAL-003` → `EVAL-022` | `keyword_trap` | `0.4618` | `0.35` | `tfidf=0.3611`, `jaccard=0.1250`, `err_code=1.0`, `module=1.0` | Shared `HTTP_401` and `ERR_JWT_EXPIRED` in `Authentication`, though `EVAL-022` is a reused password-reset UX issue rather than active session clock skew. |
| **DUP-015** | `EVAL-005` → `EVAL-023` | `keyword_trap` | `0.3758` | `0.35` | `tfidf=0.3578`, `jaccard=0.0877`, `err_code=0.5`, `module=1.0` | Shared `SQLSTATE_23505` and `INTEGRITYERROR` in `DatabasePool`, though `EVAL-023` is an admin CSV bulk import `DEF-ID` collision rather than concurrent user registration. |

---

## 7. Itemized False Negatives (`FN = 8`)

| Pair ID | Source → Candidate | Category | Score | Threshold | Component Signals | Why Missed |
| :--- | :--- | :--- | :---: | :---: | :--- | :--- |
| **DUP-009** | `EVAL-001` → `EVAL-017` | `near_duplicate` | `0.2677` | `0.35` | `tfidf=0.2760`, `jaccard=0.1186`, `err_code=0.0`, `module=1.0` | `EVAL-017` describes the same 60s international card stall during 3DS without explicitly logging `HTTP 504` or `ERR_PAYMENT_TIMEOUT`. |
| **DUP-010** | `EVAL-003` → `EVAL-018` | `near_duplicate` | `0.1707` | `0.35` | `tfidf=0.0923`, `jaccard=0.0984`, `err_code=0.0`, `module=1.0` | `EVAL-018` describes cluster NTP clock skew logging users out using operational phrasing (`renewal`, `replica`, `lag`) without JWT error codes. |
| **DUP-011** | `EVAL-005` → `EVAL-019` | `near_duplicate` | `0.2461` | `0.35` | `tfidf=0.1352`, `jaccard=0.1639`, `err_code=0.25`, `module=1.0` | `EVAL-019` mentions HTTP 500 constraint error on invite double-click without `SQLSTATE_23505` or `IntegrityError` tokens. |
| **DUP-012** | `EVAL-007` → `EVAL-020` | `near_duplicate` | `0.3152` | `0.35` | `tfidf=0.2433`, `jaccard=0.1852`, `err_code=0.0`, `module=1.0` | Both involve unescaped SQL LIKE wildcards (`%` vs `_`), scoring just below `0.35` due to different character examples. |
| **DUP-021** | `EVAL-009` → `EVAL-010` | `paraphrased_duplicate` | `0.1851` | `0.35` | `tfidf=0.0807`, `jaccard=0.0678`, `err_code=0.0`, `module=1.0` | Synonyms (`dark mode`/`night-palette`, `avatar`/`portrait thumbnail`) yield low bag-of-words overlap. |
| **DUP-022** | `EVAL-011` → `EVAL-012` | `paraphrased_duplicate` | `0.1573` | `0.35` | `tfidf=0.0522`, `jaccard=0.0303`, `err_code=0.0`, `module=1.0` | Synonyms (`CSV`/`tabular download`, `UTF-8 BOM`/`encoding signature`, `accents`/`diacritics`) share almost no exact tokens. |
| **DUP-023** | `EVAL-013` → `EVAL-014` | `paraphrased_duplicate` | `0.1983` | `0.35` | `tfidf=0.0954`, `jaccard=0.0833`, `err_code=0.0`, `module=1.0` | Synonyms (`email digest`/`bulletin`, `Redis reconnect`/`socket drop`, `duplicate`/`repeated`) defeat surface token matching. |
| **DUP-024** | `EVAL-015` → `EVAL-016` | `paraphrased_duplicate` | `0.2062` | `0.35` | `tfidf=0.1161`, `jaccard=0.0690`, `err_code=0.0`, `module=1.0` | Synonyms (`API gateway`/`reverse proxy`, `X-Correlation-ID`/`tracking tag`, `307`/`temporary location`) yield low TF-IDF cosine. |

---

## 8. Triage Recommendation Results (`MockAIProvider` Deterministic Baseline)

> **Important Scope Clarification:** These triage accuracy numbers evaluate the offline deterministic `MockAIProvider` (`deterministic-mock-v1`) rule baseline against the 16-case reference set so the automated suite executes deterministically offline (`NFR-013`). They are **not** claimed to represent live `GeminiAIProvider` accuracy, production LLM performance, or general AI capability.

| Metric | Correct / Total | Measured Value |
| :--- | :---: | :---: |
| **Severity Accuracy** | `10 / 16` | **0.6250** (`62.50%`) |
| **Priority Accuracy** | `10 / 16` | **0.6250** (`62.50%`) |
| **Module Accuracy** | `16 / 16` | **1.0000** (`100.00%`) |
| **Exact Match Accuracy** *(all 3 match)* | `9 / 16` | **0.5625** (`56.25%`) |

### Itemized Mismatches (`7` Cases)

| Case ID | Defect ID | Expected (`Sev / Pri / Mod`) | Predicted (`Sev / Pri / Mod`) | Cause of Mismatch |
| :--- | :--- | :--- | :--- | :--- |
| **TRI-005** | `EVAL-007` | `Major / P3-Medium / SearchEngine` | `Minor / P3-Medium / SearchEngine` | SQL wildcard leak lacked `error`/`fail` keywords used by mock rule. |
| **TRI-006** | `EVAL-009` | `Trivial / P4-Low / UserProfile` | `Minor / P3-Medium / UserProfile` | Mobile overlap lacked `cosmetic`/`typo` keywords. |
| **TRI-008** | `EVAL-013` | `Major / P2-High / NotificationService` | `Minor / P3-Medium / NotificationService` | Duplicate email replay lacked explicit failure keywords. |
| **TRI-011** | `EVAL-019` | `Critical / P2-High / DatabasePool` | `Critical / P1-Immediate / DatabasePool` | `500` keyword triggered `P1-Immediate` despite P2 workaround. |
| **TRI-012** | `EVAL-022` | `Minor / P3-Medium / Authentication` | `Major / P2-High / Authentication` | `fail` keyword raised priority above benign UX impact. |
| **TRI-013** | `EVAL-025` | `Blocker / P1-Immediate / PaymentProcessing` | `Minor / P3-Medium / PaymentProcessing` | Checkout UI blocker lacked `blocker`/`outage`/`crash` keywords. |
| **TRI-015** | `EVAL-027` | `Trivial / P4-Low / DatabasePool` | `Critical / P1-Immediate / DatabasePool` | Benign log message containing `"timeout"` triggered `Critical/P1`. |

---

## 9. Human Oversight Metrics (`10` Scripted Examples)

*Note: Human oversight / override rates measure human governance behavior (`ACCEPT`, `MODIFY`, `REJECT`), which is distinct from AI model classification accuracy. `PENDING` items are excluded from decision-rate denominators.*

| Metric | Count / Formula | Measured Value |
| :--- | :---: | :---: |
| **Total Examples** | `10` | **10** |
| **Pending Excluded from Denominator** | `1` (`OVR-010`) | **1** |
| **Decided Count (`ACCEPT + MODIFY + REJECT`)** | `4 + 3 + 2` | **9** |
| **Acceptance Rate** | `4 / 9` | **0.4444** (`44.44%`) |
| **Modification Rate** | `3 / 9` | **0.3333** (`33.33%`) |
| **Rejection Rate** | `2 / 9` | **0.2222** (`22.22%`) |
| **Override Rate (`(MODIFY + REJECT) / Decided`)** | `5 / 9` | **0.5556** (`55.56%`) |

*(Verified identically against both scripted evaluation records in `AIEvaluationService` and persisted `AIRecommendation` telemetry in `AITriageService.get_telemetry`.)*

---

## 10. Honest Limitations

1. **Lexical TF-IDF sensitivity to paraphrasing:** All 4 paraphrased duplicates (`DUP-021`–`DUP-024`) and 4 near-duplicates (`DUP-009`–`DUP-012`) scored below `0.35`, confirming that pure lexical similarity misses semantic synonyms without shared tokens.
2. **Surface keyword and error-code traps:** Shared error codes (`HTTP 504`, `HTTP 401`, `SQLSTATE_23505`) within the same module caused 3 false positives (`DUP-013`–`DUP-015`) despite distinct root causes.
3. **Coarse module heuristic:** Exact normalized module matching (`0.10`) provides zero signal for cross-module defects (e.g., frontend vs gateway issues sharing a root cause).
4. **Offline deterministic mock baseline:** `MockAIProvider` uses deterministic keyword matching (`0.5625` exact match) for offline test reproducibility (`NFR-013`) and is not representative of live LLM reasoning.
5. **Project-scale reference corpus:** The 28-defect / 24-pair benchmark is a curated academic test set rather than a multi-thousand-defect production dataset.

---

## 11. Engineering Interpretation

The measured `0.2500` false-positive rate on keyword traps directly validates the architectural requirement **`FR-063`** (`RISK-V2-001`): duplicate similarity scores must remain strictly advisory and must never automatically close, suppress, or reject defects without explicit `ROLE_QA_TRIAGE` / `ROLE_ADMIN` confirmation (`FR-064`). Similarly, the `0.5625` exact-match baseline on `MockAIProvider` (such as under-classifying a UI checkout blocker in `TRI-013` and over-classifying a benign `"timeout"` log in `TRI-015`) demonstrates why **`FR-070`–`FR-074`** (`RISK-V2-003`) require explicit human `ACCEPT` / `MODIFY` / `REJECT` oversight before any recommendation mutates authoritative `Defect` fields.
