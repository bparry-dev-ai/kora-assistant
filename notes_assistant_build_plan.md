# Self-Hosted AI Notes Assistant — Revised Build Plan

Written: 2026-07-08  
Project direction: private, self-hosted notes/task/idea/reminder system with iPhone capture, local AI processing, structured storage, review queue, and actionable daily brief.

---

## 1. Project goal

Build an always-on personal notes assistant that lets the user capture tasks, reminders, ideas, reference notes, links, and later voice/images from an iPhone or computer.

The system should:

- run on the always-on home server rather than the desktop PC;
- keep AI processing local using Ollama;
- store data in a script-friendly structured format rather than a human-readable notes file;
- support fast iPhone capture through Shortcuts, Siri, and Share Sheet;
- eventually support a native iOS app;
- ask clarifying questions when needed;
- create and manage categories dynamically;
- produce an actionable morning brief;
- protect against bad LLM output, storage corruption, and unauthorised access.

The original idea used Telegram and a plain-text `notes.txt`. The revised design replaces that with a private API over Tailscale, SQLite, append-only logs, and later optional native iOS app support.

---

## 2. Core design principle

The backend is the product. Shortcuts, web UI, Telegram, and the future iOS app are only clients.

This means:

- the iPhone Shortcut should collect input and send it to the server;
- the future native iOS app should use the same API as the Shortcut;
- the LLM should classify, summarise, and suggest;
- Python/backend logic should own validation, storage, security, categories, states, and escalation rules.

Do not let the LLM be the database. Let the LLM be an assistant to the database.

---

## 3. Revised high-level architecture

```text
iPhone / Mac clients
  ├── iOS Share Sheet Shortcut
  ├── Siri Shortcut
  ├── Home Screen Shortcut
  ├── Private web app over Tailscale
  └── Future native iOS app
        ↓
Tailscale private network
        ↓
FastAPI service on home server LXC
        ├── /capture
        ├── /upload
        ├── /brief
        ├── /review
        ├── /clarify
        ├── /done
        ├── /categories
        └── /status
        ↓
Local backend
  ├── SQLite database
  ├── raw_capture_log.jsonl
  ├── archive.jsonl
  ├── failed_queue.jsonl
  ├── review queue
  ├── Ollama local LLM
  └── morning brief job
```

---

## 4. Server environment

Target environment:

```text
Proxmox host
  └── LXC container
        ├── FastAPI backend
        ├── Ollama
        ├── SQLite database
        ├── morning brief job
        ├── file/log storage
        └── optional private web UI
```

Recommended deployment approach:

- Use an LXC container rather than running directly on the Proxmox host.
- Run natively in the LXC for the MVP.
- Avoid Docker-in-LXC-with-GPU for the MVP because nested GPU passthrough adds avoidable complexity.
- Keep Docker for later only if it genuinely improves maintenance.
- Use systemd services/timers rather than manually running scripts.

---

## 5. iPhone capture strategy

### 5.1 Start with Option B: Share Sheet + Shortcuts

This should be the first iPhone-native capture method.

It can support:

- sharing selected text into the assistant;
- sharing URLs/articles;
- sharing screenshots or files later;
- dictating a note through Siri;
- adding a Home Screen shortcut for quick capture;
- requesting the morning brief.

The Shortcut should be thin. It should not classify, organise, or reason. It should only gather input and send it to the backend API.

Example Shortcut actions:

```text
Share to Notes Assistant
Dictate Note
Add Task
Add Idea
Add Reminder
Get Morning Brief
Review Inbox
```

### 5.2 Transport: Tailscale

Use Tailscale so the server API is only accessible over the private tailnet.

Benefits:

- no public port forwarding;
- no public reverse proxy needed;
- works from iPhone when connected to Tailscale;
- keeps the backend private;
- avoids sending notes through Telegram.

### 5.3 Later: Option F, native iOS app

The future iOS app should talk to the same API as the Shortcut.

The first version of the native app should be simple:

```text
Capture screen
Review queue screen
Morning brief screen
Settings screen
```

Later features:

```text
voice capture
image upload
offline queue
widgets
Siri/App Intents
push notifications
category editor
mark done / snooze / clarify actions
```

Important note: Native iOS development requires macOS/Xcode for the normal workflow. Xcode is free, but it runs on macOS. The Apple Developer Program is paid if using TestFlight/App Store-style distribution. A Mac is not needed to start the backend/Shortcut version.

---

## 6. Why not Telegram as the primary interface?

Telegram is still useful as an optional fallback or notification channel, but it should not be the centre of the design.

Reasons:

- Telegram messages pass through Telegram infrastructure.
- It is less native than Siri/Share Sheet capture.
- It introduces a third-party transport layer that is unnecessary if Tailscale is already available.
- A private API over Tailscale gives more control.

Telegram could still be useful for:

- temporary notifications;
- a fallback capture method;
- testing before the iOS Shortcut/web UI is polished.

---

## 7. Storage design

The system does not need a human-readable notes file. It should use a format that works best for scripts and the LLM.

Recommended storage:

```text
data/
  notes.db
  raw_capture_log.jsonl
  archive.jsonl
  failed_queue.jsonl
  backups/
```

### 7.1 SQLite database

SQLite stores the current working state.

Good for queries like:

```text
all open tasks due this week
all unresolved inbox items older than 3 days
all quick tasks under 20 minutes
all items in the family area
all reminders for today
```

### 7.2 Append-only raw capture log

`raw_capture_log.jsonl` stores the original input exactly as received.

This should be written before any LLM processing happens.

Purpose:

- preserves the original user message;
- allows rebuilding the database later;
- protects against LLM mistakes;
- creates an audit trail;
- makes failed processing recoverable.

Example:

```json
{"raw_capture_id":"raw_20260708_103000_ab12","created_at":"2026-07-08T11:30:00+01:00","source":"ios_share_sheet","route":"auto","raw_text":"I need to have a conversation about family","metadata":{}}
```

### 7.3 Archive log

Completed tasks should move out of active working state and into the archive.

Recommended approach:

- set `status = archived` in SQLite;
- append an archive event to `archive.jsonl`.

This keeps archived data queryable while also preserving a durable history.

### 7.4 Failed queue

`failed_queue.jsonl` stores captures that could not be processed because of:

- LLM failure;
- invalid model output;
- database write failure;
- unclear data;
- file lock timeout;
- unexpected exception.

The capture should never be lost just because the AI or database has a temporary problem.

---

## 8. Core item types

The system should support more than tasks.

```text
item_type:
  task
  reminder
  idea
  reference
  inbox
```

### 8.1 Task

An action the user may complete.

Examples:

```text
Call dentist
Have a conversation about family
Set up server backup
```

### 8.2 Reminder

An item that needs a specific reminder time/date.

Examples:

```text
Remind me to call Sarah tomorrow morning
Renew insurance on 20 July
```

### 8.3 Idea

A possible future project or thought, not necessarily actionable now.

Examples:

```text
Build a dashboard for the notes assistant
Try a local OCR workflow for screenshots
```

### 8.4 Reference

Information to retrieve later.

Examples:

```text
Article link
Phone number
Useful command
Troubleshooting note
```

### 8.5 Inbox

A captured item that has not been fully understood, classified, or confirmed.

Examples:

```text
sort out the thing with Alex
look into that server thing
remember family stuff
```

---

## 9. Suggested database model

### 9.1 items table

Suggested fields:

```text
id
created_at
updated_at
source
raw_capture_id
item_type
status
title
description
area_id
effort
estimated_duration_minutes
energy_required
due_at
remind_at
priority
priority_reason
escalates_at
review_state
clarifying_question
llm_confidence
llm_reasoning_summary
last_seen_in_brief_at
times_shown_in_brief
archived_at
```

Suggested status values:

```text
open
done
archived
waiting_for_clarification
inbox
cancelled
```

Suggested review states:

```text
clear
needs_clarification
needs_review
low_confidence
invalid
```

### 9.2 areas table

Areas are main life buckets.

Suggested fields:

```text
id
name
description
aliases
created_by
created_at
active
```

Examples:

```text
family
health
server
finance
home
work
personal admin
```

### 9.3 tags table

Tags are more flexible descriptors.

Examples:

```text
conversation
appointment
proxmox
gpu
backup
relationship
urgent
```

### 9.4 item_tags table

Many-to-many join between items and tags.

### 9.5 review_queue table

Suggested fields:

```text
id
created_at
raw_capture_id
item_id
reason
question
suggested_item_json
status
resolved_at
```

Example reasons:

```text
ambiguous_category
missing_reminder_time
low_llm_confidence
unclear_item_type
needs_user_confirmation
```

### 9.6 capture_events table, optional

This could mirror or index `raw_capture_log.jsonl` inside SQLite.

Keep the JSONL as the durable append-only source either way.

---

## 10. Dynamic categories and areas

The assistant should support user-created categories and LLM-suggested categories.

Important distinction:

```text
area = main life bucket
tag = flexible descriptor
```

Example:

```text
Input: I need to have a conversation about family
area: family
tags: conversation, relationship, personal
```

The LLM can propose a new area, but backend logic should decide whether to create it.

Recommended rules:

```text
High-confidence sensible area → create automatically
Medium confidence → ask the user
Low confidence → put item in review queue
```

Guardrails:

- avoid duplicate areas such as `family`, `Family`, `family stuff`, `relationships-family`;
- check aliases before creating a new area;
- prefer tags for narrow concepts;
- use areas for broad recurring life buckets.

Before creating a new area, the system should ask internally:

```text
Does this fit an existing area?
Is it just a synonym?
Is it too narrow?
Would it be better as a tag?
```

---

## 11. Clarifying questions

The bot/server should ask clarifying questions when the missing information changes the action.

Ask when:

- reminder has no date/time;
- task is too ambiguous to act on;
- category/area is unclear and important;
- message could be task vs idea vs reference;
- a deadline is vague but important;
- required follow-up information is missing.

Do not ask when:

- the system can safely classify with good confidence;
- uncertainty is minor;
- the item can safely go to inbox;
- effort/time estimate is only approximate.

Example:

```text
User: remind me to call Sarah
System: When should I remind you?
```

Example:

```text
User: sort out the thing with Alex
System: Is this Family, Work, Friends, or Personal Admin?
```

Clarification flow:

```text
1. Capture original input.
2. Store raw capture immediately.
3. LLM identifies missing information.
4. Create review_queue item.
5. Ask user a clarification question.
6. User answers.
7. System combines original capture and answer.
8. Final item is created or updated.
```

---

## 12. Explicit routing

The system should support explicit user routing to reduce ambiguity.

Examples:

```text
todo: call dentist
idea: build a notes dashboard
note: GPU passthrough worked after driver update
remind: call Sarah tomorrow morning
reference: useful Proxmox command...
```

Explicit routes should bypass unnecessary LLM guessing, but the LLM can still enrich metadata.

Suggested routes:

```text
todo
task
idea
note
reference
remind
reminder
inbox
```

Example capture payload:

```json
{
  "client": "ios_shortcut",
  "route": "task",
  "input": {
    "text": "Call dentist tomorrow morning",
    "url": null,
    "files": []
  },
  "context": {
    "timezone": "Europe/London",
    "locale": "en-GB"
  }
}
```

---

## 13. API design

### 13.1 Core endpoints

```text
POST /capture
POST /upload
GET  /brief
GET  /review
POST /clarify
POST /done
GET  /categories
POST /categories
GET  /status
```

### 13.2 POST /capture

Main capture endpoint for Shortcuts, web UI, and future iOS app.

Example request:

```json
{
  "client": "ios_shortcut",
  "route": "auto",
  "input": {
    "text": "I need to have a conversation about family",
    "url": null,
    "files": []
  },
  "context": {
    "timezone": "Europe/London",
    "locale": "en-GB"
  }
}
```

Example successful response:

```json
{
  "status": "added",
  "item_id": "item_20260708_113000_ab12",
  "item_type": "task",
  "title": "Have a conversation about family",
  "area": "family",
  "needs_clarification": false,
  "message": "Added task under Family."
}
```

Example clarification response:

```json
{
  "status": "needs_clarification",
  "review_id": "review_20260708_ab12",
  "question": "When should I remind you?",
  "suggested_replies": [
    "Tomorrow morning",
    "This weekend",
    "No reminder needed"
  ]
}
```

### 13.3 GET /brief

Returns current generated brief.

Can support parameters later:

```text
?mode=morning
?mode=quick
?available_minutes=30
?energy=low
```

### 13.4 GET /review

Returns unresolved review queue items.

### 13.5 POST /clarify

Submits answer to a clarification question.

### 13.6 POST /done

Marks an item as done, then archives it.

### 13.7 GET/POST /categories

View, create, edit, or deactivate areas/categories.

### 13.8 GET /status

Health check endpoint.

Should report:

```text
Ollama reachable
SQLite reachable
last capture time
last brief time
failed queue count
review queue count
disk space
server time
model name
```

---

## 14. LLM responsibilities

The LLM should:

- classify captures;
- propose item type;
- propose area/tags;
- extract dates/times;
- detect reminders;
- estimate effort and duration;
- suggest clarifying questions;
- summarise reference notes;
- generate actionable morning briefs.

The LLM should not:

- directly write to the database;
- directly edit archive files;
- invent valid state values;
- create categories without backend validation;
- silently perform internet research;
- be the only copy of the original message.

---

## 15. LLM output format

For capture classification, require strict JSON.

Example:

```json
{
  "item_type": "task",
  "title": "Have a conversation about family",
  "description": null,
  "area": {
    "name": "family",
    "is_new": true,
    "confidence": 0.88,
    "reason": "The user explicitly mentioned family as the subject of the conversation."
  },
  "tags": ["conversation", "relationship"],
  "effort": "medium",
  "estimated_duration_minutes": 30,
  "energy_required": "medium",
  "due_at": null,
  "remind_at": null,
  "priority": "normal",
  "priority_reason": null,
  "escalates_at": null,
  "needs_clarification": false,
  "clarifying_question": null,
  "confidence": 0.86
}
```

Backend validation should check:

```text
item_type is valid
status is valid
effort is valid
energy_required is valid
dates are parseable
category decision is allowed
title is non-empty
confidence is numeric
```

If validation fails, save to failed queue or review queue rather than losing the capture.

---

## 16. Morning brief design

The morning brief should be actionable, not just descriptive.

Recommended structure:

```text
Morning Brief

1. Today’s recommended plan
2. Time-sensitive tasks
3. Quick wins
4. Focus block candidates
5. Reminders
6. Stale or stuck tasks
7. Ideas worth revisiting
8. Unresolved inbox / questions
```

Example:

```text
Today’s recommended plan:
1. Do first: Call the dentist — due today, quick, low energy.
2. Then: Send the family message — medium effort, likely important.
3. If you get a focus block: Work on server backup plan, session 1 of 3.
```

The brief should use:

- due dates;
- reminders;
- priority;
- stale task count;
- age of task;
- number of times shown in previous briefs;
- estimated duration;
- energy required;
- area/category;
- escalation rules.

---

## 17. Aging and escalation logic

Suggested fields:

```text
created_at
due_at
last_seen_in_brief_at
times_shown_in_brief
escalates_at
priority
priority_reason
```

Suggested rules:

```text
Overdue → urgent
Due today → urgent
Due within 3 days → high
Due within 7 days → medium/high depending on effort
Created more than 14 days ago and still open → stale
Shown in brief 5+ times without completion → stuck
Escalation date reached → raise priority
```

Useful brief language:

```text
This has appeared in your brief 6 times. Either do it, break it down, defer it, or archive it.
```

---

## 18. Review queue design

The review queue is for items that are saved but not fully trusted.

Example review item:

```json
{
  "id": "review_20260708_ab12",
  "created_at": "2026-07-08T11:25:00+01:00",
  "raw_capture_id": "raw_20260708_ab12",
  "reason": "ambiguous_category",
  "question": "Is this family, work, or personal admin?",
  "suggested_item": {
    "item_type": "task",
    "title": "Sort out the thing with Alex",
    "area": null
  },
  "status": "waiting_for_user"
}
```

The morning brief should include unresolved review items.

Example:

```text
Unresolved inbox / needs clarification:
- “sort out the thing with Alex” — is this family, work, or personal admin?
```

---

## 19. Failure handling

Capture should never fail just because the AI failed.

Failure behaviours:

```text
Ollama unavailable → save raw capture, create inbox/review item, notify user
LLM invalid JSON → save raw capture, add to failed queue/review queue
Database locked → retry, then write to failed queue
Disk nearly full → stop processing and notify user
Duplicate capture → detect and ignore or link to existing item
Morning brief fails → log error and notify user if possible
Bad archive/write → restore from latest backup or replay logs
```

Important principle:

```text
Raw capture first. AI processing second. Structured item third.
```

---

## 20. File/database locking

Use locking for writes to:

- SQLite operations where needed;
- JSONL files;
- backup creation;
- archive writes.

Even with SQLite handling concurrent access well, JSONL append and backup operations should still be protected.

This matters because the capture service and morning brief job may run at the same time.

---

## 21. Security model

### 21.1 Network security

Use Tailscale for private access.

Do not expose the API publicly for the MVP.

### 21.2 API authentication

Even on Tailscale, require an API token.

Recommended:

```text
Authorization: Bearer <token>
```

Store tokens server-side in environment files, not hardcoded into app logic.

### 21.3 Client allowlist

Support known clients:

```text
ios_shortcut
web_ui
future_ios_app
admin_script
```

Later, add per-device tokens.

### 21.4 Logging

Logs should avoid raw note contents by default.

Good log:

```text
Received capture from ios_shortcut. raw_capture_id=raw_20260708_ab12
```

Bad log:

```text
Received: my private note text...
```

### 21.5 Secrets

Use env files:

```text
/etc/notes-assistant.env
```

Restrict permissions:

```bash
chmod 600 /etc/notes-assistant.env
chmod 700 /opt/notes-assistant
chmod 600 /opt/notes-assistant/data/*
```

### 21.6 Internet research

Do not allow silent automatic web research by default.

Recommended policy:

```text
No automatic web research unless explicitly requested.
Morning brief may suggest research.
User can run an explicit /research-style action later.
```

Reason: web research changes the privacy model because private notes may become external queries.

---

## 22. Private web app

A private web app over Tailscale should come before the native iOS app.

Useful features:

```text
capture note
review queue
answer clarifying questions
mark tasks done
view morning brief
manage categories/areas
inspect failed queue
run status check
```

This may reduce the urgency of building a native app because it gives a usable management interface quickly.

---

## 23. Native iOS app path

The iOS app is a later client, not the first dependency.

Development notes:

- Xcode is free.
- Xcode runs on macOS only.
- Without a Mac, build the backend and Shortcut workflow first.
- Apple Developer Program membership is needed for TestFlight/App Store distribution.
- The app does not have to be public.
- It can be installed locally during development, distributed through TestFlight, or potentially distributed as an unlisted app later.

Recommended app phases:

```text
Phase A:
- capture
- review queue
- morning brief
- settings

Phase B:
- voice capture
- image upload
- category management
- mark done/snooze

Phase C:
- widgets
- Siri/App Intents
- notifications
- offline queue
```

---

## 24. MVP scope

Recommended MVP:

```text
FastAPI backend
Tailscale-only access
API token authentication
SQLite notes.db
raw_capture_log.jsonl
archive.jsonl
failed_queue.jsonl
LLM capture classification
strict JSON validation
item types: task, reminder, idea, reference, inbox
dynamic areas/categories
review queue
clarifying questions
basic actionable morning brief
Shortcuts capture via Share Sheet and Siri
systemd service for API
systemd timer or cron for morning brief
status endpoint
basic backups and locking
```

Not MVP:

```text
native iOS app
voice transcription
image understanding
automatic web research
public web access
Docker deployment
complex weekly review
full notification action system
```

---

## 25. Suggested build sequence

### Session 1 — Backend foundation

```text
Create LXC
Install Python
Set up project directory
Create virtual environment
Install FastAPI/Uvicorn/SQLite dependencies
Create notes.db schema
Create data directory
Add raw_capture_log.jsonl, archive.jsonl, failed_queue.jsonl
Create /status endpoint
Run FastAPI locally
```

### Session 2 — Capture API

```text
Create POST /capture
Add API token authentication
Write raw capture before all processing
Add explicit route detection
Save simple items to SQLite without LLM first
Return useful JSON response
Test with curl
```

### Session 3 — Ollama + LLM classification

```text
Install/configure Ollama
Pull chosen model
Create classify_capture prompt
Force strict JSON output
Validate model output
Save valid items
Send invalid items to review/failed queue
```

### Session 4 — iPhone Shortcuts

```text
Create Share Sheet Shortcut
Create Dictate Note Shortcut
Connect over Tailscale
POST to /capture
Show server response
Test URL, text, and dictated captures
```

### Session 5 — Review queue and clarification

```text
Create review_queue table
Create GET /review
Create POST /clarify
Ask clarification when needed
Resolve review item after answer
```

### Session 6 — Categories and areas

```text
Create areas/tags tables
Seed basic areas
Allow LLM-proposed areas
Add duplicate/synonym checks
Allow category creation
Add category listing endpoint
```

### Session 7 — Morning brief

```text
Create brief generator
Add aging/escalation rules
Create actionable daily plan
Include ideas and unresolved inbox items
Expose GET /brief
Add scheduled morning job
```

### Session 8 — Private web UI

```text
Add simple Tailscale-only web interface
Review inbox
Answer clarifications
Mark done
Archive tasks
Manage categories
View morning brief
```

### Session 9+ — Polish and future app prep

```text
Improve prompts
Improve data model
Add backups/replay tools
Add file upload endpoint
Prepare API docs for native iOS app
Start iOS app when Mac access is available
```

---

## 26. First backend file structure

```text
/opt/notes-assistant/
  app/
    main.py
    config.py
    auth.py
    storage.py
    models.py
    capture.py
    classify.py
    categories.py
    review_queue.py
    brief.py
    archive.py
    locking.py
  prompts/
    classify_capture.txt
    clarify_question.txt
    morning_brief.txt
    category_match.txt
  data/
    notes.db
    raw_capture_log.jsonl
    archive.jsonl
    failed_queue.jsonl
    backups/
  scripts/
    run_morning_brief.py
    backup_now.py
    replay_raw_log.py
  systemd/
    notes-assistant.service
    notes-morning-brief.timer
    notes-morning-brief.service
```

---

## 27. Key open questions to return to later

The following were intentionally deferred:

### Usefulness questions

- What should priority mean: deadline, importance, consequence, energy fit, emotional weight, or a blend?
- Should the morning brief recommend deep work first or quick wins first?
- Should the assistant know usual available time blocks?
- Should tasks be automatically broken into sessions?
- Should stale tasks be reframed, deferred, or archived automatically?
- Should duplicate or similar tasks be merged?

### Data model questions

- Should every item preserve the original message forever?
- Should manual database editing be supported or avoided?
- Should areas be hierarchical or flat?
- Should tags be user-curated or mostly automatic?
- Should ideas have a separate scoring/review system?
- Should reference notes support semantic search later?

### Operational questions

- Debian or Ubuntu LXC?
- systemd timer or cron for morning brief?
- Where should backups go outside the LXC?
- Should the database be backed up to another device over Tailscale?
- Should status/error notifications use Telegram, ntfy, email, or the future app?
- Should the API use HTTP only over Tailscale or HTTPS internally?

---

## 28. Recommended current decision set

Use this as the working decision baseline:

```text
Primary capture: iOS Shortcuts + Share Sheet
Transport: Tailscale
Backend: FastAPI
Storage: SQLite + JSONL append-only logs
AI: Ollama local model
Interface now: Shortcuts + private web UI
Interface later: native iOS app
Telegram: optional fallback only
Notes format: structured database, not human-readable text
Raw truth: append-only raw_capture_log.jsonl
Review: dedicated review queue
Archive: SQLite archived status + archive.jsonl
Security: Tailscale + API token + minimal logging
Research: explicit only, not automatic by default
```

---

## 29. Guiding rules

```text
Capture should never fail because AI failed.
Raw input should be saved before processing.
The LLM should suggest; backend code should decide.
The API should be designed once and reused by all clients.
Shortcuts should stay thin.
The native app should come later, after the backend proves useful.
No public exposure is needed for the MVP.
```

