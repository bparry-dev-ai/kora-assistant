# Kora — Self-Hosted AI Notes Assistant · Consolidated Build Plan

> **Status:** authoritative. Written 2026-07-10. Supersedes and merges
> `PROJECT_BRIEF.md` (v1), `PROJECT_BRIEF_v3.md`, and `notes_assistant_build_plan.md`.
> Those three are kept for history only — this file is the single source of truth.

---

## 0. Decisions locked (2026-07-10)

These were the open forks across the three briefs. Resolved:

| Decision | Choice | Notes |
|---|---|---|
| **Capture transport** | iOS Shortcuts → HTTPS over **Tailscale** → FastAPI | Private path. No Telegram. |
| **Push channel** | Self-hosted **ntfy** | Morning brief, failure alerts. |
| **Storage** | **SQLite** (`items` + `areas`) + append-only JSONL logs | Not a human-readable notes file. |
| **AI** | **Ollama** local (`qwen2.5:7b`), structured JSON output | LLM suggests, code decides. |
| **MVP scope** | **Lean core + dynamic categories** | Capture→classify→store→brief, plus areas the LLM/scripts can create via a simple request (backend validates first). Review-queue clarification round-trip, tags, aging/escalation, and web UI are **scaffolded but deferred**. |
| **Dev/deploy model** | **Build on Windows PC → deploy to LXC** | Code must run on Windows for local testing (mock LLM mode), target Linux LXC for prod. Every deploy step documented. |
| **Deployment** | Proxmox **LXC, native (no Docker)**, GPU shared in, **systemd** | |

---

## 1. Goal

An always-on personal notes assistant. Capture tasks, reminders, ideas, and reference
notes from an iPhone at any time (even when the desktop PC is off). A **local** AI
classifies and tags each capture; a **prioritized morning brief** is pushed daily.
Self-hosted, private, free to run. The phone is the interface; the user never edits the
datastore directly.

## 2. Core principles (settled — do not relitigate)

1. **The backend is the product.** Shortcuts, web UI, and any future native iOS app are
   thin clients over one shared HTTP API.
2. **The LLM suggests; backend code decides.** The model emits strict JSON only. All
   validation, storage, category creation, and state transitions are owned by Python.
   The LLM never writes the database.
3. **Raw capture first, always.** The original text is appended to
   `raw_capture_log.jsonl` *before* any LLM call. A bad parse can never lose a note.
4. **Capture must never fail because the AI failed.** Ollama down / invalid JSON / DB
   locked → the capture still lands (raw log + `failed_queue.jsonl` + an `inbox` item).
5. **No public exposure.** Everything rides the tailnet. Bearer token on every request.

## 3. Architecture

```text
iPhone
  ├── Shortcuts: "Add to Kora", "Kora done", "What's my day?"   ──┐ HTTPS over Tailscale
  └── ntfy app  ◄────────── push (brief, alerts) ──────────┐      │
                                                           │      ▼
Proxmox host                                               │
  └── LXC container (GPU shared in, Tailscale in-container) │
        ├── Ollama            → qwen2.5:7b @ localhost:11434 │
        ├── kora-api (FastAPI/uvicorn, systemd)  ── binds Tailscale IP only
        ├── ntfy server (systemd)  ── binds Tailscale IP only ┘
        ├── morning brief (systemd timer ~07:00) → ntfy push
        └── data/  (SQLite + JSONL logs + backups)
```

No port forwarding, no public IP, no reverse proxy.

## 4. Repository layout (this Windows repo → deploys to `/opt/kora`)

```text
kora_assistant_local/
  PLAN.md                     ← this file (source of truth)
  README.md                   ← quickstart: run locally (mock) + deploy to LXC
  requirements.txt
  .env.example                ← copy to .env (local) / /etc/kora/env (prod)
  .gitignore
  app/
    __init__.py
    config.py                 ← env-driven settings (paths, token, model, ntfy)
    main.py                   ← FastAPI app + routes
    auth.py                   ← bearer-token dependency
    db.py                     ← SQLite connection, WAL, schema init
    models.py                 ← pydantic request/response models
    storage.py                ← raw log, failed queue, item CRUD (code owns writes)
    llm.py                    ← Ollama client + MOCK mode + strict-JSON enforcement
    classify.py               ← classify orchestration + output validation
    categories.py             ← area resolve / dynamic create with guardrails
    brief.py                  ← deterministic priority engine + LLM prose
    ntfy.py                   ← push helper (plain HTTPS PUT)
  prompts/
    classify_capture.txt
    morning_brief.txt
  scripts/
    run_morning_brief.py      ← invoked by systemd timer
    backup_now.py             ← nightly sqlite .backup
    seed_areas.py             ← seed starter areas
  systemd/
    kora-api.service
    kora-brief.service
    kora-brief.timer
    kora-backup.service
    kora-backup.timer
  tests/
    test_capture.py           ← runs on Windows with MOCK llm, no Ollama needed
  data/                       ← runtime only, gitignored
    notes.db
    raw_capture_log.jsonl
    failed_queue.jsonl
    backups/
```

## 5. Data model (SQLite, WAL mode)

Merged from v3 (`tasks`) and the build plan (`items` + `areas`). Lean, but shaped so the
deferred features slot in without a migration rewrite.

```sql
CREATE TABLE areas (
  id           INTEGER PRIMARY KEY,
  name         TEXT NOT NULL UNIQUE,     -- normalized key, e.g. "family"
  display_name TEXT NOT NULL,            -- "Family"
  aliases      TEXT NOT NULL DEFAULT '[]', -- JSON array of alias strings
  created_by   TEXT NOT NULL DEFAULT 'seed', -- seed|user|llm
  created_at   TEXT NOT NULL,
  active       INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE items (
  id            INTEGER PRIMARY KEY,
  created_at    TEXT NOT NULL,           -- ISO 8601, local tz
  updated_at    TEXT NOT NULL,
  source        TEXT NOT NULL,           -- ios_shortcut|web_ui|admin_script
  raw_capture_id TEXT NOT NULL,          -- links to raw_capture_log.jsonl
  raw_message   TEXT NOT NULL,           -- original text, never overwritten
  item_type     TEXT NOT NULL DEFAULT 'inbox', -- task|reminder|idea|reference|inbox
  status        TEXT NOT NULL DEFAULT 'open',  -- open|done|archived
  title         TEXT NOT NULL,
  description   TEXT,
  area_id       INTEGER REFERENCES areas(id),
  effort        TEXT,                    -- quick|medium|deep
  estimated_duration_minutes INTEGER,
  due_at        TEXT,                    -- ISO date/datetime or NULL
  remind_at     TEXT,
  priority      TEXT NOT NULL DEFAULT 'normal', -- low|normal|high|urgent
  priority_reason TEXT,
  escalates_at  TEXT,                    -- date → bump priority in code
  llm_confidence REAL,
  times_shown_in_brief INTEGER NOT NULL DEFAULT 0,
  last_seen_in_brief_at TEXT,
  done_at       TEXT,
  archived_at   TEXT
);

CREATE INDEX idx_items_status ON items(status);
CREATE INDEX idx_items_due ON items(due_at);
```

**Deferred tables (scaffolded, created empty or added later):** `tags`, `item_tags`,
`review_queue`, `capture_events`. Not needed for the lean core.

## 6. Capture flow (`POST /capture`)

```text
1. Auth (bearer token) → reject if bad.
2. Append raw JSON to raw_capture_log.jsonl  ← BEFORE anything else.
3. Explicit route? ("todo:", "idea:", "remind:", "note:/reference:") → skip type guessing.
4. Call Ollama (classify_capture prompt, strict JSON schema). MOCK mode returns a
   deterministic stub so this runs on Windows with no Ollama.
5. Validate output (enum checks, dates via dateparser, title non-empty).
      - invalid/unparseable → retry once → on fail: write failed_queue.jsonl,
        create an `inbox` item from raw text, return status="saved_to_inbox".
6. Resolve area (see §7). 
7. INSERT item in a transaction (code owns the write).
8. Return JSON: {status, item_id, item_type, title, area, message}.
```

### Request / response shape

```json
// request
{ "client": "ios_shortcut", "route": "auto",
  "input": { "text": "Call the dentist tomorrow morning" },
  "context": { "timezone": "Europe/London" } }

// response
{ "status": "added", "item_id": 14, "item_type": "task",
  "title": "Call the dentist", "area": "health",
  "message": "Added task under Health." }
```

## 7. Dynamic categories (the one rich feature in the MVP)

The LLM proposes an area name + confidence; **backend decides** whether it exists, maps
to an alias, or gets created:

```text
resolve_area(proposed_name, confidence):
  1. Normalize (lowercase, trim, strip punctuation).
  2. Exact match on areas.name → use it.
  3. Match against any area's aliases → use that area.
  4. Fuzzy match (close string) to an existing area → use it (prevents
     "family" / "Family" / "family stuff" duplicates).
  5. No match:
       - confidence ≥ 0.80  → create area (created_by='llm'), use it.
       - else               → assign to default 'inbox' area, item_type stays inbox.
```

- `POST /categories {name, display_name?, aliases?}` — explicit create (for scripts/user).
- `GET  /categories` — list active areas.
- Starter seed (via `scripts/seed_areas.py`): `inbox, family, health, home, finance,
  work, personal, server`.

This satisfies "start simple but let the LLM/scripts add categories through a simple
request" without the full review-queue clarification machinery.

## 8. Morning brief (`GET /brief` + scheduled push)

1. **Code computes deterministically** (numbers are always right): open counts, overdue,
   due-soon countdowns, escalations (`escalates_at` passed → bump `priority`, persist),
   quick wins, stale (>14d) and stuck (shown 5+×) flags.
2. **LLM writes prose only** into the target shape:
   - Header: N open, X time-sensitive, Y quick wins.
   - 🔴 Do first (time-sensitive, with countdowns)
   - ⚡ Quick wins
   - 🟡 Small block (medium effort)
   - 🔵 Deep focus (multi-session progress — deferred until parent/child lands)
   - 💡 "If you only have 30 min…" suggestion
   - 📥 Unresolved inbox items needing a decision
3. Delivered as an **ntfy push** (title = header line, body = brief).
4. **Failure handling:** systemd timer `Persistent=true`; `OnFailure=` unit pushes a
   plain "brief failed" ntfy PUT (no dependency on the API or Ollama).

## 9. Security

- API + ntfy bind to the **Tailscale interface only**. Nothing on LAN/WAN.
- **Bearer token** in every request header, checked by `auth.py`. Token in
  `/etc/kora/env` (chmod 600), loaded via systemd `EnvironmentFile=`.
- Ollama bound to localhost (default; verify).
- Services run as a dedicated non-root user; `chmod 700 /opt/kora`, `600` on `data/*`.
- Logs never contain raw note text — log `raw_capture_id`, not content.
- No automatic web research. Ever, in MVP.

## 10. Reliability

- `kora-api`: systemd `Restart=always`, `RestartSec=5`.
- SQLite WAL + transactions on all writes; `raw_message` + raw log preserve originals.
- Nightly `sqlite3 notes.db ".backup"` → `data/backups/`, keep 14 (systemd timer).
- Any parse/route failure → raw text to inbox + `failed_queue.jsonl`; user is told.
- (Post-MVP) 15-min health watchdog timer curls `/status`, pushes ntfy on failure.

## 11. Build sequence (each ≈ one session)

Development happens on the Windows PC against **MOCK LLM mode** (no Ollama needed). A
deploy checklist in `README.md` covers the LXC side.

- **S1 — Foundation (this session):** repo scaffold, `config`, `db` + schema init,
  `auth`, `storage` (raw log + failed queue + item CRUD), `GET /status`, `POST /capture`
  with MOCK classifier, `seed_areas`. Runnable + tested on Windows via uvicorn.
- **S2 — Categories:** `categories.py` resolve/create with alias & fuzzy guards,
  `GET/POST /categories`, wire into capture. Tests.
- **S3 — Real LLM:** `llm.py` Ollama client + strict JSON, `classify.py` validation +
  retry/fallback, `prompts/classify_capture.txt`. (Deploy + `ollama pull` on LXC here.)
- **S4 — Morning brief:** `brief.py` priority engine + prose, `prompts/morning_brief.txt`,
  `ntfy.py`, `scripts/run_morning_brief.py`, `GET /brief`.
- **S5 — Deploy & wire the phone:** systemd units, Tailscale-in-LXC, ntfy server, the
  three iOS Shortcuts, end-to-end test from the phone. `scripts/backup_now.py` + timer.
- **S6 — Complete/edit + query intents:** `POST /done`, candidate matching, "Kora done"
  Shortcut, simple queries.

**Deferred (post-MVP, already accounted for in the schema/layout):** review-queue
clarification round-trip, tags, aging auto-reframe, multi-session parent/child tasks,
private web UI, voice (Whisper), image upload, native iOS app.

## 12. Tech stack

Proxmox LXC (Debian/Ubuntu) · shared NVIDIA GPU · Tailscale in-container · Ollama +
qwen2.5:7b · Python 3.11+ · FastAPI + uvicorn · sqlite3 (stdlib) · dateparser · httpx ·
ntfy (self-hosted) · iOS Shortcuts · systemd (service + timers).

## 13. Open questions to revisit later (parked, not blocking)

- Priority semantics: deadline vs importance vs energy-fit vs a blend?
- Brief: recommend deep work first or quick wins first?
- Should Kora learn the user's usual free time blocks?
- Areas hierarchical or flat? (MVP: flat.)
- Backup destination outside the LXC (another Tailscale device)?
- HTTP-only over tailnet vs `tailscale cert` TLS (iOS Shortcuts may warn on plain HTTP).
