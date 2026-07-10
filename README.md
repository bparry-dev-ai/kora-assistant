# Kora — Self-Hosted AI Notes Assistant

Private, always-on notes/task assistant. Capture from iPhone → local AI classifies →
prioritized morning brief pushed daily. Runs on a Proxmox LXC; nothing leaves your infra.

**Full design & decisions:** see [PLAN.md](PLAN.md) (the source of truth).

---

## Status

Session 1 (foundation) is built: FastAPI backend, SQLite schema, raw-capture log +
failed queue, bearer auth, dynamic categories, and `/status` + `/capture` + `/categories`,
all runnable on Windows in **MOCK LLM mode** (no Ollama needed).

Next: real Ollama classification (S3), morning brief + ntfy (S4), deploy + Shortcuts (S5).

---

## Run locally on the Windows dev box (MOCK mode)

From the repo root (`kora_assistant_local/`):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

Copy-Item .env.example .env      # dev defaults are fine (mock mode, local token)

python -m scripts.seed_areas     # create the starter areas
python -m pytest -q              # run the test suite

# Serve the API:
python -m uvicorn app.main:app --reload
```

Then hit it (token from `.env`, default `dev-local-token-change-me`):

```powershell
$H = @{ Authorization = "Bearer dev-local-token-change-me" }
Invoke-RestMethod http://127.0.0.1:8000/status -Headers $H

Invoke-RestMethod http://127.0.0.1:8000/capture -Method Post -Headers $H `
  -ContentType "application/json" `
  -Body '{"input":{"text":"Call the dentist tomorrow morning"}}'
```

In MOCK mode the classifier is a deterministic stub — good enough to build and test the
whole pipeline. Real classification arrives with Ollama in Session 3.

---

## Deploy to the Proxmox LXC (summary — expanded per session in PLAN.md §11)

1. **LXC:** Debian/Ubuntu, GPU shared in (`/dev/nvidia*` binds), Tailscale in-container
   (share `/dev/net/tun`). Create a non-root `kora` user; app lives in `/opt/kora`.
2. **Python:** `python3 -m venv /opt/kora/.venv && pip install -r requirements.txt`.
3. **Config:** copy `.env.example` → `/etc/kora/env`, set a real `KORA_TOKEN`
   (`python -c "import secrets;print(secrets.token_urlsafe(32))"`), set
   `KORA_HOST` to the **Tailscale IP**, `KORA_DATA_DIR=/opt/kora/data`,
   `KORA_LLM_MODE=ollama`. `chmod 600 /etc/kora/env`.
4. **Ollama:** install, `ollama pull qwen2.5:7b`, confirm GPU inference.
5. **systemd:** install units from `systemd/` (added in Session 5), enable
   `kora-api.service` + brief/backup timers.
6. **Phone:** install the three iOS Shortcuts pointing at the Tailscale URL with the
   bearer token; install the ntfy app and subscribe to your topic.

Security invariants (see PLAN.md §9): binds to Tailscale only, bearer token on every
request, Ollama on localhost, logs never contain note text.

---

## Layout

```
app/        FastAPI backend (config, db, auth, storage, llm, classify, categories, main)
prompts/    LLM prompt templates
scripts/    seed_areas, run_morning_brief, backup_now
systemd/    service + timer units (from Session 5)
tests/      pytest suite (runs in MOCK mode, no Ollama)
data/       runtime SQLite + JSONL logs + backups (gitignored)
```
