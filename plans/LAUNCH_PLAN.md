# PrivyMed launch plan (agent instructions)

Source: "PrivyMed: Market Readiness and Launch Plan", 2026-12-06. This file is binding for coding work in this repository.

**Goal (owner decision 2026-12-06): PrivyMed becomes a business.** Current phase: **2 (research release)**. Gate 1 passed 2026-12-06. The **PKLI upgrade** phase (below) runs alongside Phase 2: unlocked by the owner on 2026-12-16.

## Rules

1. **Work in phase order.** Do not start a task from a later phase until the gate before it is marked passed in this file by the owner. Open tasks of an earlier phase may continue. If asked to do out-of-phase work, say which phase it belongs to and ask the owner to confirm.
2. **The test sets are spent.** Milestone 8 (E-012) has run. Never run test-ID or test-OOD again (CLAUDE.md rule 3). Any change to detectors, rules, prompts or checkpoints is a new versioned release, developed and evaluated on dev only. An accuracy claim for a new release needs a new evaluation set (task 3.8).
3. **No features outside this plan.** If an idea comes up, add it to `plans/IDEAS.md`, do not build it.
4. **Owner tasks are not yours.** Tasks marked OWNER need the owner (meetings, lawyer, decisions). You may prepare material for them when asked, but never mark them done.
5. **Claims.** Never claim compliance, certification, anonymisation or perfect accuracy (for example "HIPAA compliant", "GDPR compliant", "anonymised data", "certified", "100% accurate"). Disclaimers that deny these claims are allowed and should stay ("not a certified de-identification tool", "no compliance claim", "de-identification is not anonymisation"). Allowed positive wording: "detects and redacts personal identifiers in clinical text", "runs fully inside your network", "redaction stores no document text", "measured accuracy X on a published synthetic benchmark".
6. **Each task:** tests pass, docs updated, show the diff and wait for approval before committing, then tick the box here in the same commit.

## Phase 1: Evidence - DONE

- [x] 1.1 test-OOD gold review. Done differently from the plan: gold reviewed by Claude under the OOD.md protocol; owner checked a random 20 notes, agreement 77.7%. Disclosed in README and docs/REPORT.md
- [x] 1.2 test-OOD frozen (201 notes, `data/manifests/ood_v1.json`)
- [x] 1.3 Milestone 8 final run (E-012, `reports/eval/final/m8_final.json`, commit `284dc24`) with the sensitivity analysis; results in README and docs/REPORT.md
- [x] 1.4 Release v1.1 of the detection pipeline (dev only, never test):
  - spans ending mid-token ("V4-V6" -> "[ID_3]-[ID_4]6", "Rubina ji" -> "[PATIENT_4]i"): snap to whole words
  - spans including whitespace ("Mayo Hospital Lahore" -> "[HOSPITAL_3][ADDRESS_4]")
  - clinical codes redacted as ID (ICD-10 "E11.9", ECG leads "V4", "V6")
  - document the indexed-label limit (one person can get several numbers), or link partial names (idea R3)
  - add the cases above as regression tests; report dev results as v1.1 in docs/EXPERIMENTS.md
- [x] 1.5 Setting to disable dataset uploads; documented as off for institute deployments.
  - Done 2026-12-06: `PRIVYMED_UPLOADS` (`0`, `false`, `off`, `no` = off); the Dockerfile sets `0`.
  - OWNER decision 2026-12-06: uploads are OFF in hospital deployments; the dataset library is for synthetic data on the demo only.

**Gate 1:** Milestone 8 results published. [x] passed 2026-12-06 (owner)

## Phase 2: Research release (target Dec 2026 to Feb 2027) - CURRENT

- [x] 2.0 Bring the docs in line: ROADMAP.md row 2b (frozen), PROJECT_STATUS "Next task" and test counts, a link from both to this plan
- [x] 2.1 Two-page security and privacy summary (`docs/SECURITY_SUMMARY.md`) for a hospital IT head and ethics committee, from README, docs/WEB.md and docs/THREAT_MODEL.md. Must state plainly: what is stored (redaction: nothing; uploaded synthetic datasets: yes), what is not implemented (MFA, SSO, email, penetration test), the measured accuracy with its limits, and the review method of test-OOD
- [x] 2.2 Public release: rebuild the Hugging Face Space with the new landing page; all wording follows rule 5. OWNER: one full run of the Space in a real browser. Rebuilt 2026-12-09 with release 1.1.0 / model v1.1 (Space commit 8cbd632); footer checked in headless Edge. Owner's real-browser run done 2026-12-09 with `tests/fixtures/owner_test_note_2026-12-06.txt`: redaction runs, the v1.1 fixes work, offsets after the Urdu line and emoji are correct
- [x] 2.3 Performance benchmark on a typical CPU-only server (no GPU): notes per hour and memory for the hybrid. The laptop timings in E-012 are not enough for a hospital IT head. Measured on the owner's laptop (CPU only, labelled); the pilot server is measured in Phase 3 (E-014)
- [x] 2.4 Versioning: model and release version shown in the UI and API; release notes per version; v1.0 = the Milestone 8 systems
- [x] 2.5 Product decision (OWNER, agent prepares the comparison): which model the product ships. DeBERTa beats the hybrid on both test sets (test-OOD missed characters 1.0% vs 1.2%) but is slower and larger. Needs a DeBERTa ONNX export and the 2.3 benchmark (idea R4). Decided 2026-12-09: keep the RoBERTa hybrid; re-compare both on the pilot's held-out notes in 3.8 (`docs/MODEL_CHOICE.md`)
- [x] 2.6 Pilot pack (agent drafts, owner edits): one-page product sheet, pilot proposal (scope, duration, what the hospital provides, what PrivyMed provides, success criteria), and a demo script using synthetic notes only
- [ ] 2.7 OWNER: lawyer (company registration with SECP, terms, privacy policy, data processing agreement, pilot agreement, liability and insurance)
- [ ] 2.8 OWNER: list five teaching hospitals or research offices; get one pilot meeting

**Gate 2 (owner marks):** one pilot agreement signed. [ ] passed

## PKLI upgrade (unlocked by the owner 2026-12-16; runs alongside Phase 2)

Source: "PrivyMed upgrade plan for PKLI", 2026-12-16 (https://claude.ai/artifact/YZeKVCjEQzejSwSm6PmPXR), approved by the owner the same day. PKLI asked for more categories, millions of records and wide tables, a stronger model, and a reliable live demo. Rules 1 to 6 above apply: synthetic data only, test sets spent, no compliance claims, show the diff before committing to `main`. It covers parts of Phase 3 tasks 3.2, 3.4 and 3.5: those parts are marked "covered by PKLI P1" there, and the Phase 3 boxes stay open until their remaining parts and Gate 2 are done.

- [x] P0 Demo reliability and a scale benchmark of today's system: `scripts/demo_preflight.py`, `docs/pilot/DEMO_DAY_CHECKLIST.md`, `scripts/benchmark_scale.py`, `docs/SCALE_BENCHMARK.md` (branch `phase0-demo-reliability`, commit `dceb3ab`)
- [x] P1 Bulk engine (branch `phase1-scale`, merged into `main` 2026-12-17 after the owner's approval): length-bucketed batching with an optional token cap (dev parity 0 of 600 notes differ, CPU and CUDA); `privymed-batch` for JSONL, CSV and Excel (streaming, workers, resume with settings check, counts-only report); optional GPU (`--device cuda`, separate environment); fail-safe column-aware tables; keyed consistent pseudonyms; `docs/BATCH.md`; 1,000,000 synthetic CSV rows measured in 3 h 03 min on the laptop GPU (`reports/eval/scale/phase1_1m_run.json`); independent review done and its findings fixed.
- [x] P2 More categories (merged 2026-12-17/18, owner approval): 19 types (`docs/CATEGORIES_V2.md`, owner decisions on ages, occupation/employer and GROUP), schema, evaluator, policy and web, generator v2 with dataset v2 and a held-out eval-v2 set, `regex_v2` rules (E-016), RoBERTa baseline (E-017). PKLI's own list is still to come
- [x] P3 Model bake-off (merged 2026-12-18, owner approval): RoBERTa, DeBERTa-v3, OpenMed PII Small, mmBERT, each alone and in the v2 hybrid; Privacy Filter zero-shot helper; GLiNER not run; single pre-registered eval-v2 run (E-020). Owner chose OpenMed PII Small hybrid as model v2.0 (release 1.3.0, `docs/MODEL_CHOICE.md`), with rule H (E-021, E-023), ONNX (E-022) and speed (`docs/SCALE_BENCHMARK.md`)
- [ ] P4 Validation on PKLI's approved held-out notes (after their approval, on their premises; same as 3.8), then the live demo at PKLI (OWNER). Tool ready 2026-12-22: `privymed-pilot`, `docs/pilot/VALIDATION_KIT.md`; not yet used on real notes

## Phase 3: Paid pilot (target Mar to Jun 2027)

**Opened early by the owner on 2026-12-22**, before Gate 2, for three features only: 3.3 sign-off, 3.4 and the Word and PDF part of 3.5, on synthetic data, on a separate branch reviewed before `main`. Gate 2 stays open.

- [ ] 3.1 On-premises package: one-command install (Docker), offline operation, update package, admin guide. Measure speed and memory on the pilot server with `scripts/benchmark_cpu.py` (replaces the laptop number from 2.3)
- [ ] 3.2 Batch processing: many documents per job, progress, retry, per-job report (counts only). Covered by PKLI P1 (`privymed-batch`); open here: running it on the pilot server
- [ ] 3.3 Review workflow for batches: in-session review and correction already exists (plan 004); add a review queue, reviewer sign-off and a release certificate (model version, policy, reviewer, counts, date). Built 2026-12-22 on the Phase 3 branch for bulk jobs: `privymed-signoff` (`docs/SIGNOFF.md`); open: owner review, sign-off inside the web app (idea R19)
- [ ] 3.4 Consistent surrogates per patient across a job, and date shifting that keeps intervals. Consistent keyed codes covered by PKLI P1 (`--mode pseudonym`); built 2026-12-22 on the Phase 3 branch: `--patient-field`, `--shift-dates` (`docs/BATCH.md` 4a); open: owner review, use on pilot data
- [ ] 3.5 Input formats needed by the pilot hospital (decide with the owner: PDF, DOCX, CSV, HL7/FHIR, OCR). CSV and JSONL covered by PKLI P1; Word and PDF text built 2026-12-22 on the Phase 3 branch: `privymed-docs` (`docs/DOCUMENTS.md`); open: owner review, HL7/FHIR, OCR
- [ ] 3.6 Encryption at rest for stored files, backups with a tested restore, malware scanning for uploads
- [ ] 3.7 OWNER: external penetration test; agent fixes its findings
- [ ] 3.8 Validation on the hospital's real notes, on their premises, under the agreement, with human annotators; validation report. This is the new evaluation set for any accuracy claim after v1.0. Re-compare the RoBERTa and DeBERTa hybrids on the held-out notes (decision 2.5)

**Gate 3 (owner marks):** works on real notes, one reference customer. [ ] passed

## Phase 4: Commercial launch (target from Jul 2027)

- [ ] 4.1 SSO (Azure AD / Google Workspace) and MFA
- [ ] 4.2 Licence keys for on-premises installs
- [ ] 4.3 Monitoring, alerts, status page, incident response plan, support process
- [ ] 4.4 Versioned public API with keys and documentation
- [ ] 4.5 Urdu-script and Roman-Urdu name detection (ideas R1; new evaluation set first)
- [ ] 4.6 OWNER: pricing, sales material, 2 or 3 references
