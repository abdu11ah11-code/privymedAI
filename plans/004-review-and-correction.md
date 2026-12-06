# Plan 004 — in-session review and correction (redesign Phase 6)

Owner decision 2026-12-06: review and correction in the redaction tool, with the original and the redacted text side by side (not the system comparison, idea R9). Nothing is stored.

## Behaviour

- After **Redact**, the result shows two panels side by side (stacked on narrow screens): **Detected** (the original with highlights) and **Redacted**.
- **Remove a false positive:** click (or Enter/Space on) a highlight in Detected. It is struck through and drops out; click again to restore.
- **Add a missed entity:** select text in Detected and choose a type from the bar that appears. Leading/trailing spaces are trimmed; a selection that crosses a line break, overlaps a highlight, or is over 200 characters is refused with a message.
- **Apply corrections** redacts again with exactly the reviewed spans (no detection). Until then the Redacted panel is marked out of date and Copy/Download are disabled. **Undo corrections** returns to the detected spans.
- Signed-in users: the institute policy still decides mode and numbering, and spans of types the policy excludes are dropped by the server. Each applied correction is one audited redaction (counts only), like any other.

## API

- `POST /api/redact` takes optional `spans: [{start, end, label}]` (code points, at most 1,000). When present, detection is skipped. The server validates them like predictions (in bounds, start < end, known labels; overlaps are merged by the redactor, so sending the detected spans back unchanged always works) and answers 422 without echoing values. Status: DONE 2026-12-06. The response gains `reviewed: true`.
- Static build: the same field skips the in-browser model.

## Tests

- pytest: reviewed spans are used as given; invalid spans give 422 with no text in the body; the policy drops excluded types; the audit records counts.
- vitest: selection-to-offset mapping (including characters outside the BMP), trimming, refusals, remove/restore.
- Screenshots at 1440 / 834 / 390 px in headless Edge (UI review standard).

## Not in scope

- Comparing systems (R9), storing reviewed documents, reviewer sign-off workflows.
