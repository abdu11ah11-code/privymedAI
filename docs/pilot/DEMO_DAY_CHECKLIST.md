# Demo-day checklist (live server on the laptop)

Synthetic notes only. Use this with `docs/pilot/DEMO_SCRIPT.md`.

## Why the server can fail to start (found 2026-12-16, PKLI Phase 0)

| Cause | What happens | Fix |
|---|---|---|
| `uv run privymed-serve` re-checks the lock file and contacts github.com (the spaCy model wheel) every time | Without internet, or behind a hotel/hospital Wi-Fi login page, it waited ~46 s and then exited with code 2; the server never started. With internet it adds 4 to 8 s. (Manual check on the owner's laptop, not a committed script.) | Start with `uv run --no-sync ...` (or `.venv\Scripts\python`). The preflight below does this. The server itself needs no network. |
| Port 8000 already in use (an earlier server, or another app; on 2026-12-16 another app on this laptop held 8000) | The server loads the model, then exits with `[Errno 10048]` after ~8.5 s | The preflight checks the port first and tells you to use `--port 8010` |
| A fresh checkout | `models/` and `web/dist/` are not in git: no model means no hybrid, no `web/dist` means no page. A new `.venv` needs `uv sync` (34 s offline from a warm uv cache; with an empty cache it downloads several GB: NOT MEASURED) | Demo only from the laptop's prepared checkout; the preflight checks model files and `web/dist` |
| First start after a reboot | The 497 MB model is read from disk; Windows Defender real-time protection is on and may scan it. First preflight in a new environment: start-up 18.5 s; later runs 7.5 to 8.0 s. A cold start straight after a reboot: NOT MEASURED | Run the preflight 30 minutes early: this warms the disk cache |

## 30 minutes before

1. Laptop on mains power. Close other development servers.
2. From the repository root:

   ```powershell
   uv run --no-sync python scripts/demo_preflight.py
   ```

   It checks the environment, the port, the model files (SHA-256 against the export record) and the web page, starts the server **with network access blocked**, waits until the hybrid is loaded, redacts one synthetic note, and prints `READY http://127.0.0.1:8000/`. Leave that window open: closing it (or Ctrl+C) stops the server.
3. Open the printed address. Sign in as the institute owner (see DEMO_SCRIPT.md) and redact one fixture note.
4. If it says `NOT READY`, do what the message says. If it is still not ready 15 minutes before, switch to the fallback.

## Fallback (decide 15 minutes before, not during the demo)

1. **Public static Space**: https://huggingface.co/spaces/faceabdu11aahh/privymed. It runs in the visitor's browser and downloads the int8 model (~125 MB) on first use, so open it once on the venue Wi-Fi beforehand. It has no accounts, policy or audit screens. If it shows as sleeping or building, it can take minutes to wake (NOT MEASURED): wake it before you leave.
2. **Recorded video** of the full demo on the laptop (OWNER: record it once and keep it offline on the laptop).

## After

Stop the server (Ctrl+C in the preflight window). Delete nothing: redaction stores no document text.
