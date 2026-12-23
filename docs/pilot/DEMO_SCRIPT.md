# PrivyMed demo script (synthetic notes only)

About 15 minutes. **Use synthetic notes only.** Never paste a real note into a demo, even if the hospital offers one.

## Before the meeting

- Start the server app on your laptop 30 minutes early with `uv run --no-sync python scripts/demo_preflight.py` and wait for `READY` (see `docs/pilot/DEMO_DAY_CHECKLIST.md`; a plain `uv run` needs internet), signed in as an institute owner with the hybrid (model v2.0), numbered labels and the default types.
- Or open the public demo: **https://huggingface.co/spaces/faceabdu11aahh/privymed**. It runs in the browser and needs no sign-in. It uses the same model v2.0 and rules as the hospital version (19 types), with compressed weights; it has no accounts, policies or fake-value mode.
- Have open:
  - `tests/fixtures/owner_test_note_2026-12-06.txt`: a synthetic discharge summary with Pakistani names, CNIC, phone numbers, Roman Urdu and an Urdu line;
  - `docs/SECURITY_SUMMARY.md`, to hand to IT.

## 1. The problem (2 minutes)

Show the synthetic discharge summary and ask: "How long would it take your staff to remove every name, number and address from 500 of these?" Point out the hard parts:
- names in free text ("Her son, Bilal Qureshi");
- the same person written three ways;
- phone numbers in different formats.

## 2. Redact it (3 minutes)

- Upload the note (Upload .txt) and press Redact.
- Show the side-by-side view: every highlight has a type, and the legend counts them.
- **Show the other modes through the policy.** Signed in, redaction follows the institute policy, so the mode switch on the redaction screen does not apply. Open **Settings & policy** and change the replacement to Mask, then to Surrogate (invented values). After each change, go back and press Redact again. Explain when each mode is useful, and point out that the institute, not the user, chooses. Set it back to Label (numbered) afterwards.
- On the public Space, modes can be switched directly, but only Label and Mask exist there.

## 3. Be honest about misses (3 minutes)

Scroll to the Roman-Urdu line. "Bilal" in "Beta Bilal kal follow-up ke liye aayega" is **not** detected, and neither is the name in the Urdu-script line. Say plainly:
- "This is why a person reviews every note. On notes in styles it has never seen, it left about 1 in 100 identifier characters visible in our final test."
- "Urdu and Roman-Urdu names are a known gap we are working on."

Then select "Bilal" and add it as a PATIENT in the review screen to show the correction step. Apply the correction.

## 4. Policy and audit (3 minutes)

- **Settings & policy** (already seen in section 2): the institute decides the types and the mode. Names cannot be switched off.
- **Audit log:** each redaction appears as counts only. "Redaction stores no document text. Here is the summary your IT team can check."

## 5. Where it runs (2 minutes)

- It runs on one server inside your network. Redaction stores no document text, and there is no telemetry.
- Large files (CSV, Excel, JSONL) are redacted in bulk on the same server with `privymed-batch`, and a stopped job can continue.
- Be clear about what is not built yet:
  - single sign-on and multi-factor authentication;
  - reading scanned documents (OCR);
  - a fully offline installer.

## 6. The ask (2 minutes)

"We would like to run a six-week pilot on your premises. Your annotators mark a sample of real notes, we measure PrivyMed against them, and you get a validation report." If they want to see how, show the marking page on synthetic notes (`docs/pilot/VALIDATION_KIT.md`, Rehearse). Hand over the pilot proposal.

## Do not say

"HIPAA compliant", "GDPR compliant", "anonymised", "certified", or "100% accurate". The allowed wording is in `plans/LAUNCH_PLAN.md`, rule 5.
