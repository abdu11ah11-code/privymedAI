# PrivyMed — results report

_Milestone 12 summary of Milestones 2–9. Every number below is copied from a committed report; the source is given for each table. Synthetic data only; no compliance claim._

## 1. Question

How well do five families of methods find personal information (PII) in clinical-style text, both **in format** (familiar document styles) and **out of format** (unseen styles)?

- rules (regular expressions);
- Microsoft Presidio (spaCy NER + recognisers);
- fine-tuned transformer token classifiers (RoBERTa-base, DeBERTa-v3-base);
- a local LLM (Qwen 3.5 4B through Ollama, few-shot prompt);
- a hybrid (RoBERTa plus three rules, each justified by a measured error pattern).

## 2. Data

| Split | Notes | Gold spans | How it was made |
|---|---:|---:|---|
| train | 4,000 | 44,747 | 19 template families |
| dev | 600 | 6,835 | 5 other families; all tuning and model selection |
| test-ID | 1,000 | 12,924 | 5 other families, in formats seen in training |
| test-OOD | 201 | 2,638 | Written by a local LLM in unseen styles with planted values; gold reviewed |

- **Splits are by template family,** so no test note shares a template with a training note (sources: `reports/data/v1_report.md`, `data/manifests/ood_v1.json`).
- **Entities:** nine types (PATIENT, STAFF, DATE, PHONE, EMAIL, CNIC, ID, ADDRESS, HOSPITAL), Pakistani and international formats, and offset-safe text noise.
- **test-OOD gold:** reviewed by Claude (Anthropic) under the documented protocol ([OOD.md](OOD.md)); a random sample of 20 notes checked by the owner, agreement 77.7%.

## 3. Method

- **Evaluation** ([EVALUATION.md](EVALUATION.md)): strict micro F1 (exact start, end and type) is primary; boundary, partial and overlap modes and the share of PII characters left uncovered ("missed") are secondary. 95% intervals from a 1,000-resample document bootstrap.
- **Development on dev only.** Rule cues must occur in train/dev text (a test enforces it). Transformers: 3 seeds each; the median dev seed was pre-registered (`configs/selected_models.yaml`). LLM prompt and few-shot examples from train. Hybrid rules chosen from dev error analysis (E-007).
- **One final run** (E-012): the test sets were read once by `privymed-final`, which refuses a dirty tree, a second run, or any change to the systems since the test-OOD review began (a SHA-256 fingerprint of code, config and weights).

## 4. Results

### 4.1 Dev (selection only)

| System | Dev strict F1 | Source |
|---|---:|---|
| Regex | 0.980 | E-001 |
| Presidio | 0.731 | E-002 |
| RoBERTa `roberta_s7` | 0.984 | E-003–E-005 |
| DeBERTa `deberta_s42` | 0.9945 | E-003–E-005 |
| Qwen LLM, prompt v2 | 0.959 | E-006 |
| Hybrid | 0.994 | E-007 |

### 4.2 Final test results (E-012, `reports/eval/final/m8_final.json`)

| System | test-ID strict F1 [95% CI] | test-ID missed chars | test-OOD strict F1 [95% CI] | test-OOD missed chars |
|---|---|---:|---|---:|
| Regex | 0.9071 [0.9023, 0.9121] | 14.4% | 0.5127 [0.4915, 0.5365] | 53.6% |
| Presidio | 0.6793 [0.6733, 0.6855] | 12.7% | 0.5305 [0.5047, 0.5566] | 18.0% |
| RoBERTa | 0.9850 [0.9824, 0.9874] | 54 of 198,012 | 0.8074 [0.7843, 0.8299] | 1.3% |
| **DeBERTa** | **0.9952 [0.9940, 0.9963]** | **15 of 198,012** | **0.8515 [0.8312, 0.8704]** | **1.0%** |
| Qwen LLM | 0.9301 [0.9251, 0.9346] | 4.8% | 0.8200 [0.7987, 0.8404] | 5.9% |
| Hybrid | 0.9890 [0.9871, 0.9909] | 19 of 198,012 | 0.8318 [0.8087, 0.8540] | 1.2% |

The hybrid was scored with the PyTorch RoBERTa backbone; the web app runs the ONNX export, identical on all 600 dev notes (E-010) but not run on test.

### 4.3 Speed (E-012; one laptop: Ryzen 7, RTX 4050 6 GB; median of 3 runs of single-note timing on 100 test-ID notes, LLM 20; throughput by mode is in E-012)

| System | p50 ms per note |
|---|---:|
| Regex | 0.64 |
| Presidio | 37.6 |
| RoBERTa | 13.9 |
| DeBERTa | 33.5 |
| Qwen LLM | 3,880 |
| Hybrid | 23.5 |

### 4.4 Sensitivity of test-OOD to the review

Scored on three golds over the same notes (planted values only; plus review-added spans; final), the ranking was unchanged except one swap, hybrid vs LLM on the planted-only gold, whose paired 95% CI of the F1 difference, [−0.0301, 0.0057], includes 0. Kendall's tau against the final ranking: 0.867 and 1.0.

## 5. Findings

1. **In format, fine-tuned transformers are close to ceiling.** DeBERTa misses 15 of 198,012 PII characters on test-ID; the dev scores transferred to unseen template families.
2. **Out of format, every system drops.** The transformers lose 14–18 F1 points and miss 1.0–1.3% of PII characters. A dev score near 0.99 says little about new document styles.
3. **Rules do not travel.** Regex is competitive in format (0.907) and collapses out of format (0.513, half the PII characters missed).
4. **The LLM generalises best relative to its own in-format score** (−0.11 F1) but on test-OOD misses four to six times more characters than the transformers and is about 100–300 times slower.
5. **The hybrid helps RoBERTa** on both sets (+0.004 and +0.024 F1, fewer missed characters), but the pre-registered DeBERTa variant beats it everywhere. RoBERTa was made primary on dev because DeBERTa's lead there was within seed noise and RoBERTa is about 2x faster and 32% smaller (E-003–E-005); on test-ID, DeBERTa's interval does not overlap the hybrid's (on test-OOD they overlap; no paired test was pre-registered for this pair), so the deployed hybrid trades some accuracy for speed and size.
6. **Presidio out of the box** is the weakest system in format: its generic recognisers do not match this schema's boundaries and types.

## 6. Limits

- Synthetic data only, generated by the same author who wrote the rules (mitigated by the train/dev-only cue rule, not removed).
- test-OOD gold: one AI reviewer plus a 20-note owner audit at 77.7% agreement, not multiple trained annotators; review conventions are listed in [OOD.md](OOD.md).
- Timings come from one laptop and one session.
- Missing even 1% of PII characters means a real document could leak identifiers. Nothing here shows suitability for real patient data.
