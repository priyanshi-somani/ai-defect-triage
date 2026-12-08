# Project Risk Register & Traceability Matrix

**Course:** CISC 594 – Software Testing Principles & Techniques (Harrisburg University)  
**Project Name:** AI-Assisted Bug Triage & Defect Management System  
**Document Reference:** `docs/risk-register.md`  
**Version:** 2.0 (Version 1 & Version 2 Verified Baseline)  

---

## 1. Risk Engineering Methodology

This document maintains the project Risk Register in accordance with course software testing and quality assurance principles. 

For every major system capability, risks are analyzed and managed using a five-stage engineering traceability model:

$$\text{Capability} \longrightarrow \text{Undesired Event} \longrightarrow \text{Risk Analysis} \longrightarrow \text{Mitigation Requirement} \longrightarrow \text{Verification Test}$$

### Qualitative Risk Matrix Scoring
- **Likelihood:** Low (1), Medium (2), High (3)
- **Impact:** Low (1), Medium (2), High (3), Critical (4)
- **Risk Level:**  
  - **High:** $\ge 8$  
  - **Medium:** $4 - 6$  
  - **Low:** $\le 3$

---

## 2. Version 1 Risk Register

The following risks pertain directly to the core deterministic defect management and evidence validation foundation in Version 1.

| Risk ID | Capability | Undesired Event | Risk Description & Consequence | Likelihood | Impact | Risk Level | Mitigation Requirement | Linked Verification Test | Status |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :--- | :--- | :---: |
| **RISK-V1-001** | Defect Lifecycle Management | Invalid or illegal state transition | Defect bypasses triage (e.g., `Open` &rarr; `Closed`), moves to `Fixed` without progress, or bypasses QA retest. Unverified code reaches production. | Medium (2) | Critical (4) | **High (8)** | `FR-021`, `FR-022`, `FR-025`, `FR-030` | `TC-WF-001` to `TC-WF-006` | Mitigated by FSM Design |
| **RISK-V1-002** | Role-Based Access Control | Unauthorized operation & privilege escalation | Developer or Reporter closes a defect, self-approves a fix, alters triage priority, or modifies another user's defect. Breaks separation of duties. | High (3) | Critical (4) | **High (12)** | `FR-031`, `FR-032`, `FR-035`, `FR-036`, `FR-037` | `TC-AUTH-001` to `TC-AUTH-008` | Mitigated by RBAC Policy |
| **RISK-V1-003** | Evidence Quality Validation | Missing or poor evidence admitted to triage | Defect with empty reproduction steps, missing environment, or vague symptoms is promoted to development. Causes severe engineering delays and unreproducible bug reports. | High (3) | High (3) | **High (9)** | `FR-011`, `FR-012`, `FR-013`, `FR-014`, `FR-015` | `TC-EVID-001` to `TC-EVID-006` | Mitigated by Quality Gate |
| **RISK-V1-004** | Concurrency Control | Silent data overwrites during concurrent edits | User A and User B open the same defect concurrently; User A saves edits, and User B unknowingly overwrites them with stale data. Data loss and inconsistent state. | Medium (2) | High (3) | **Medium (6)** | `FR-056`, `FR-057`, `FR-058`, `FR-059`, `FR-060` | `TC-CONC-001` to `TC-CONC-004` | Mitigated by Optimistic Locking |
| **RISK-V1-005** | Audit & Traceability | Lost or tampered defect history | Critical mutations (status change, reassignment, severity alteration) occur without an audit entry, or history is altered. Prevents auditability and professor evaluation. | Low (1) | High (3) | **Low (3)** | `FR-049`, `FR-050`, `FR-051`, `FR-052`, `NFR-004` | `TC-HIST-001` to `TC-HIST-004` | Mitigated by Immutable DB Log |
| **RISK-V1-006** | Defect Assignment | Unaccountable development progress | Defect moves to `In Progress` without an assignee, or developer works on another developer's task without coordination. Leads to orphaned work or race conditions. | Medium (2) | Medium (2) | **Medium (4)** | `FR-023`, `FR-033`, `FR-034` | `TC-WF-003`, `TC-AUTH-005`, `TC-AUTH-006` | Mitigated by Assignee Guard |
| **RISK-V1-007** | Defect Resolution | Fix submitted without diagnostic details | Defect is marked `Fixed` without root-cause documentation or fix commit reference. QA cannot verify fix mechanics or prepare regression tests. | Medium (2) | Medium (2) | **Medium (4)** | `FR-024` | `TC-WF-004` | Mitigated by Field Precondition |
| **RISK-V1-008** | Verification & Retest | Unverified defect closure | Defect is closed directly after fix submission without staging retest by QA. High likelihood of defect recurrence or regression in production. | Medium (2) | Critical (4) | **High (8)** | `FR-025`, `FR-026`, `FR-035` | `TC-WF-005`, `TC-WF-006`, `TC-AUTH-007`, `TC-AUTH-008` | Mitigated by Retest Gate |

---

## 3. Version 2 Risk Register (AI Decision Support — Verified Evidence)

The following risks govern the design and verification of Version 2 guardrails, privacy controls, fail-open resiliency, and empirical evaluation. Risk scores reflect inherent severity/likelihood under the project scoring matrix and are **not** artificially reduced after test execution.

| Risk ID | Capability | Undesired Event | Risk Description & Consequence | Likelihood | Impact | Risk Level | Mitigation Requirement | Verification Test & Empirical Evidence | Status |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :--- | :--- | :---: |
| **RISK-V2-001** | Duplicate Detection | False Positive duplicate match | Unrelated defect is misidentified as a duplicate and suppressed. A critical bug goes unaddressed in production. | High (3) | Critical (4) | **High (12)** | `FR-063`, `FR-064`, `FR-065`: System **never** automatically suppresses/closes defects; duplicate confirmation requires `ROLE_QA_TRIAGE` or `ROLE_ADMIN`. | `TC-AI-DUP-003`–`006`, `TC-AI-EVAL-001`, `TC-V2-SYS-001`: Verified zero auto-suppression & QA-only confirmation; empirical eval measured `FP=3`, `FPR=0.2500` (`DUP-013`–`015`), proving human review necessity. | Mitigated & Verified (Issues #35, #38, #39) |
| **RISK-V2-002** | Duplicate Detection | False Negative duplicate match | Legitimate duplicate is missed by similarity model. Results in redundant developer debugging effort. | Medium (2) | Low (1) | **Low (2)** | `FR-061`, `FR-062`, `FR-083`, `FR-084`: Multi-signal lexical similarity (TF-IDF cosine + keyword/error-code + module match) measured honestly on labeled evaluation dataset. | `TC-AI-DUP-001`, `TC-AI-DUP-002`, `TC-AI-EVAL-001`, `TC-V2-SYS-001`: Known duplicates rank #1; empirical eval measured `Recall=0.3333` (`TP=4`, `FN=8` on near/paraphrased pairs `DUP-009`–`012`, `021`–`024`) in `v2-evaluation-results.md`. | Mitigated & Measured (Issues #35, #38, #39) |
| **RISK-V2-003** | AI Triage Verification | Over-reliance on inaccurate AI recommendation | AI recommends incorrect severity (e.g., marks Blocker as Trivial). Critical defect is deprioritized. | Medium (2) | High (3) | **Medium (6)** | `FR-067`–`FR-074`, `FR-084`: AI output stored separately as advisory `PENDING`; human `ACCEPT`/`MODIFY`/`REJECT` workflow and override telemetry enforced. | `TC-AI-TRI-001`–`008`, `TC-AI-EVAL-002`, `TC-AI-EVAL-003`, `TC-V2-SYS-002`–`004`: Verified `ACCEPT`/`MODIFY`/`REJECT` + OCC + audit; eval measured `MockAIProvider` `exact_match=0.5625` & scripted `override_rate=0.5556`. | Mitigated & Verified (Issues #36, #38, #39) |
| **RISK-V2-004** | AI Service Integration | Malformed / hallucinated AI response payload | External LLM returns non-JSON text or schema-violating field values, causing runtime parsing crashes. | Medium (2) | High (3) | **Medium (6)** | `FR-075`, `FR-076`, `FR-077`: Strict Pydantic v2 + domain enum validation; discard malformed AI output safely and fail open to human triage. | `TC-AI-GRD-001`, `TC-AI-GRD-002`, `TC-AI-GRD-006`, `TC-V2-SYS-005`: Verified malformed JSON, invalid enums (`Fatal`/`Urgent`), extra fields, and bad confidence return `502` with `0` DB mutations. | Mitigated & Verified (Issues #37, #39) |
| **RISK-V2-005** | Service Availability | AI service outage / timeout blocks defect workflow | External AI provider is down, rate-limited, or timing out. Testers are blocked from logging or triaging bugs. | Medium (2) | High (3) | **Medium (6)** | `FR-080`, `FR-081`, `FR-082`, `NFR-013`–`015`: `AI_ENABLED=false` default, timeout/exception fail-open handling, and V1 core isolation (`TC-SYS-004`). | `TC-AI-GRD-003`–`005`, `TC-SYS-004`, `TC-V2-SYS-006`, `TC-V2-SYS-008`: Verified `504` timeout & `502` outage fail cleanly while full V1 create-to-close lifecycle succeeds (`0` AI imports/calls in V1 core). | Mitigated & Verified (Issues #37, #39) |
| **RISK-V2-006** | Data Privacy & Security | Transmission of sensitive credentials / PII to LLM | Defect description or logs contain API keys, passwords, or customer PII that leak to third-party AI provider. | Medium (2) | Critical (4) | **High (8)** | `FR-078`, `FR-079`: Pre-transmission regex/heuristic sanitization filter redacting keys, bearer tokens, passwords, internal URLs/IPs, and email PII before AI calls. | `TC-AI-PRIV-001`–`004`, `TC-V2-SYS-007`: Spy `AIProvider` confirmed redaction markers only (`0` raw synthetic secrets leaked), metadata counts-only, and original DB `Defect` preserved. | Mitigated & Verified (Issues #37, #39) |

---

## 4. Risk Mitigation Lifecycle & Verification Strategy

1. **Pre-Implementation Verification:**  
   Every Version 1 and Version 2 risk in Sections 2 and 3 is tied to specific Functional Requirements (`FR-xxx`) dictating backend architectural enforcement.
2. **Implementation Verification:**  
   As each feature is implemented, the corresponding verification tests (`TC-xxx`) execute in automated `pytest` suites.
3. **Formal System Test Verification:**  
   Prior to tagging `v1.0.0` and `v2.0.0`, all high and medium risks demonstrate verified test execution in [testing/v1-system-test-results.md](testing/v1-system-test-results.md) (for V1) and [testing/v2-system-test-results.md](testing/v2-system-test-results.md) (for V2) with zero unresolved failures.
