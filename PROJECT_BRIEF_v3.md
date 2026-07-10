# Project Brief v3: Self-Hosted AI Notes Assistant (Siri + Tailscale edition)

> Supersedes v1 (2026-07-07) and v2 (2026-07-08). This is the handoff doc for building.
> v2 change: user never reads the notes store — SQLite + code-owned writes, LLM outputs
> JSON/prose only. v3 change: **Telegram replaced by a self-hosted API over Tailscale**,
> captured via Siri/iOS Shortcuts, with **self-hosted ntfy** for push. Telegram remains
> a documented fallback (Appendix A).

## 1. Goal
Always-on personal notes system. Capture from iPhone at any time ("Hey Siri, add
note…"), local AI organizes and tags, prioritized morning brief daily. Self-hosted,
private, free to run. User never reads the datastore directly — the phone is the
only interface.

## 2. Transport decision (v3)
- **Capture & queries:** iOS Shortcuts → HTTPS POST over **Tailscale** to a small
  **FastAPI** service in the LXC. Siri-native ("Hey Siri, add note" → dictation →
  POST). Tailscale runs in the background on iOS, so this works away from home.
- **Push (server → phone):** self-hosted **ntfy** + ntfy iOS app. Delivers the
  morning brief, failure alerts, and future reminders.
- **Privacy:** note content never leaves your infrastructure. Caveat: instant iOS
  push requires ntfy to relay a *poll request* (message ID only, not content)
  through ntfy.sh → APNs; the app then fetches the content from your server.
  Acceptable metadata leak; alternative is delayed delivery with no upstream.
- **Why not Telegram:** third-party transport, weaker Siri integration. It's the
  fastest-to-build option though — see Appendix A if the Shortcuts UX disappoints.

## 3. Server hardware
i7-8700 / GTX 1080 8GB / 24GB RAM / Proxmox. Comfortably runs a 7-8B model on GPU;
headroom for Whisper (voice, later) loaded on demand.

## 4. Architecture

```
iPhone ──(Tailscale WireGuard tunnel)──────────────┐
  ├── Shortcuts: "Add note", "Done", "What's up?"  │ POST/GET
  └── ntfy app  ◄── push (brief, alerts) ──┐       │
                                           │       ▼
Proxmox host                               │
   └── LXC container (GPU shared in)       │
         ├── Ollama            -> qwen2.5:7b, localhost:11434
         ├── api.py (FastAPI)  -> systemd svc, bound to Tailscale IP only
         ├── ntfy server       -> systemd svc (or binary), Tailscale IP only
         ├── morning_brief.py  -> systemd timer ~7 AM -> ntfy push
         ├── notes.db (SQLite) -> single source of truth
         └── backups/          -> nightly .backup snapshots (+ git export)
```
No port forwarding, no public IP, no reverse proxy — everything rides the tailnet.

## 5. Data model (SQLite) — unchanged from v2

```sql
CREATE TABLE tasks (
  id            INTEGER PRIMARY KEY,          -- shown to user as #12 when useful
  created_at    TEXT NOT NULL,                -- ISO 8601, local timezone
  text          TEXT NOT NULL,
  section       TEXT NOT NULL DEFAULT 'INBOX',-- INBOX|TODO|SCHEDULING|PROJECTS|ARCHIVE
  effort        TEXT,                         -- quick|medium|deep
  time_estimate TEXT,                         -- freeform: ~15m, ~1h, ~half-day
  due_date      TEXT,                         -- ISO date or NULL
  escalate_date TEXT, escalate_to TEXT,       -- e.g. 2026-07-13 -> HIGH
  priority      TEXT,                         -- LOW|MEDIUM|HIGH or NULL
  status        TEXT NOT NULL DEFAULT 'open', -- open|done
  done_at       TEXT,
  parent_id     INTEGER REFERENCES tasks(id), -- multi-session sub-tasks
  raw_message   TEXT NOT NULL                 -- original captured text, never lost
);
```
- `raw_message` guarantees a bad LLM extraction never loses information.
- Multi-session projects = parent + child rows; parent auto-done in code.
- Relative dates → LLM converts (today's date injected), cross-checked by
  `dateparser`; on disagreement, return a clarification choice to the Shortcut.

## 6. API + Shortcuts flow (api.py)

**Endpoints (JSON):**
- `POST /message`  — free text in; router handles it (add/complete/edit/query).
  Response: `{reply: "...", choices?: [{id, label}...]}`.
- `POST /choice`   — user's pick from a returned choices list (confirmation step).
- `GET  /brief`    — current brief on demand ("Hey Siri, what's my day?").
- `GET  /health`   — for monitoring.

**iPhone Shortcuts (each Siri-invokable):**
1. **"Add note"** — Dictate/Ask for Text → POST /message → show reply notification
   ("Added #14 to TODO [quick] [~20m]").
2. **"Note done"** — Dictate → POST /message → if `choices` returned, native
   **Choose from List** → POST /choice → confirmation. This replaces Telegram's
   inline buttons with an equally safe native picker.
3. **"What's on my plate"** — GET /brief or POST a query → Siri reads reply aloud.

**Router logic (unchanged in spirit from v2):**
- LLM classifies message → strict JSON via Ollama structured output (JSON schema).
- Unparseable → retry once → fall back to `add` into INBOX. Capture never fails.
- All DB writes by code in transactions (WAL mode); LLM only extracts fields,
  matches candidates, and writes prose.
- **add** → extract fields → INSERT → reply. Low confidence → INBOX.
- **complete/edit** → candidate IDs from compact open-task list in prompt →
  `choices` in response → tap in Shortcut → UPDATE. Single high-confidence match
  may auto-apply with an "undo" choice included.
- **query** → code runs SQL → LLM writes the short answer.

## 7. Morning brief (morning_brief.py)
1. Code computes deterministically: overdue, due-soon countdowns, escalations
   (`escalate_date` passed → bump `priority`, persist), quick wins, multi-session
   progress.
2. LLM writes prose only, into the v1 target shape: header counts; 🔴 do first;
   ⚡ quick wins; 🟡 small block; 🔵 deep focus (progress); 💡 "if you only have
   30 min…" suggestions. Numbers come from code, so they're always right.
3. Delivered as an **ntfy push** (title = header line, body = brief). Tapping the
   notification shows full text in the ntfy app.
4. **Failure handling:** systemd timer with `Persistent=true`; `OnFailure=` unit
   pushes "morning brief failed" via ntfy (a plain HTTPS PUT — no dependency on
   api.py or Ollama). Generous Ollama timeout for cold model load; set
   `OLLAMA_KEEP_ALIVE` if desired.

## 8. Security checklist
- **Network:** api.py and ntfy bind to the **Tailscale interface only** — nothing
  listens on LAN/WAN. Tailscale ACLs can restrict access to just your iPhone +
  admin machine. This replaces v2's Telegram user-ID whitelist.
- **Defense in depth:** static bearer token in the Shortcut's request header,
  checked by api.py (protects against other tailnet devices/guests). Token in
  `/etc/notes-api/env`, chmod 600, systemd `EnvironmentFile=`.
- **ntfy:** enable auth (`deny-all` default + user/token); random topic names;
  understand the upstream poll-request relay (message IDs transit ntfy.sh, content
  does not).
- Ollama bound to localhost only (default; verify).
- LXC unprivileged if GPU sharing allows; services run as a dedicated non-root user.
- HTTPS optional inside the tailnet (WireGuard already encrypts); Tailscale
  cert or plain HTTP over tailnet both acceptable. Note: iOS Shortcuts may warn on
  plain HTTP; `tailscale cert` gives a proper TLS cert for the node name if needed.
- Backups stay on your own machines — no cloud copies by default.

## 9. Reliability checklist
- api.py: systemd `Restart=always` + `RestartSec=5`.
- **Watchdog:** a 15-min systemd timer curls `GET /health`; on failure pushes an
  ntfy alert. (This is the monitoring Telegram couldn't easily give us.)
- SQLite WAL mode; transactions on all writes; `raw_message` preserves originals.
- Nightly `sqlite3 notes.db ".backup backups/notes-YYYYMMDD.db"`, keep 14;
  optional JSONL export committed to a local git repo for diffable history.
- Fallback rule: any routing/parse failure → save raw text to INBOX and say so.
- Shortcut failure mode: if the tailnet/server is unreachable, the Shortcut shows
  an error — nothing is silently lost, but there is no offline queue (accepted for
  MVP; Apple Notes/Reminders can serve as manual overflow).

## 10. Deployment
LXC + native (no Docker for MVP), GPU shared in via /dev/nvidia* binds.
Caution: host NVIDIA driver version must exactly match container userland libs and
breaks on host driver upgrades — pin/plan upgrades. Budget Session 1 for this.
Tailscale installed *in the LXC* (needs /dev/net/tun shared in — standard LXC
tweak) so the API has its own tailnet identity; alternative is host networking.

## 11. Deferred (post-MVP)
- **Voice notes beyond Siri dictation:** local Whisper (faster-whisper) for audio
  files; Siri dictation covers most voice capture already.
- Ad-hoc reminders ("ping me at 4pm") via ntfy scheduled delivery — natural fit.
- Photos/screenshots, weekly review digest, email delivery, web dashboard (PWA).

## 12. MVP scope & build sequence
MVP = Siri text capture with tagging, complete-via-picker, basic queries, morning
brief pushed via ntfy.

1. **Session 1 — Foundation:** LXC + GPU share, Ollama, `ollama pull qwen2.5:7b`,
   verify GPU inference + structured-output mode. Tailscale in the LXC.
2. **Session 2 — API skeleton + ntfy:** FastAPI with /health + echo /message,
   bound to tailnet, bearer token; ntfy server + iOS app + test push.
3. **Session 3 — Capture:** DB schema/module, add-intent extraction, INSERT,
   "Add note" Shortcut on the phone. Test end-to-end via Siri.
4. **Session 4 — Complete/edit + queries:** candidate matching, choices/choice
   round-trip, "Note done" + query Shortcuts.
5. **Session 5 — Morning brief:** priority engine, prose generation, systemd timer
   + OnFailure alert, health watchdog, backup job.

Estimate: **5-7 sessions** (~1.5 h each) with Claude writing the code — up from v2
(Shortcuts building + ntfy setup replace Telegram's free chat UI). Preferred build
approach (from v1): run Claude Code on the server for direct iteration.

## 13. Tech stack
- Proxmox LXC (Debian/Ubuntu), shared NVIDIA GPU, Tailscale in-container
- Ollama + qwen2.5:7b (structured output / JSON schema mode)
- Python: FastAPI + uvicorn, `sqlite3` (stdlib), `dateparser`, `requests`
- ntfy (self-hosted, auth enabled, ntfy.sh upstream for instant iOS push)
- iOS Shortcuts (3 Siri-invokable shortcuts)
- systemd service (api) + timers (brief, watchdog, backup)
- SQLite `notes.db` as the single source of truth

## Appendix A — Telegram fallback (v2 design)
If the Shortcuts UX proves clunky (dictation friction, automation flakiness), the
v2 Telegram design drops in with minimal change: bot.py replaces api.py, inline
keyboards replace the choices round-trip, user-ID whitelist replaces network auth,
Telegram push replaces ntfy. DB, router, priority engine, and brief generation are
transport-agnostic and carry over untouched. See PROJECT_BRIEF_v2.md.
