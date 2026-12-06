# Portfolio notes (for the owner)

_Every number here is in `docs/REPORT.md` with its source file. Re-check before reusing; do not round further._

## Resume bullets

- Built PrivyMed, a reproducible benchmark for de-identifying synthetic clinical text, comparing regex rules, Microsoft Presidio, fine-tuned RoBERTa/DeBERTa, a local 4B LLM and a hybrid on frozen in-format and out-of-format test sets.
- Fine-tuned DeBERTa-v3-base to 0.995 strict F1 in format and 0.852 on unseen note styles, versus 0.907 / 0.513 for regex rules; reported every score with document-bootstrap 95% CIs from a single pre-registered final run.
- Designed leakage controls: template-family splits, a test enforcing that every rule cue occurs in train/dev text, and a SHA-256 fingerprint of code, config and weights that blocks the final evaluation if any system changed.
- Shipped a FastAPI + React app with role-based institute accounts and an in-browser ONNX demo on Hugging Face; the ONNX fp32 model is prediction-identical to PyTorch on all 600 dev notes.

## Questions to prepare

1. **Why is test-OOD so much harder?** Unseen styles; the models learned template regularities. Evidence: 14–18 F1 points lost by every transformer.
2. **Why deploy the RoBERTa hybrid if DeBERTa is better?** Chosen on dev under a stated rule (within seed noise → prefer the efficient model); RoBERTa is about 2x faster and 32% smaller. On test-ID DeBERTa's lead is clear, so this is an explicit accuracy-for-size trade-off.
3. **How do you know the test set did not leak into development?** Family splits, cue lint test, runner refuses test splits by name and hash, one-shot `privymed-final` with the fingerprint check.
4. **How trustworthy is the test-OOD gold?** Reviewed by Claude under a written protocol, 20-note owner audit at 77.7% agreement; the sensitivity analysis over three golds changed the ranking by one indistinguishable swap.
5. **Why strict F1 and characters missed?** Strict F1 is the comparable NER score; missed characters measure what actually leaks.
6. **What would you do with real data?** Nothing without ethics approval and a data agreement; de-identification is not anonymisation, and even 1% missed characters can expose a person.
