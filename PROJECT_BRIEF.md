# Project Brief: Self-Hosted Telegram AI Notes Assistant

> Handoff doc — everything needed to start building in a fresh session. Written 2026-07-07.

## 1. Goal
An always-on personal notes system. Capture notes from phone or computer at any time
(even when my PC is off), have a **local** AI organize/tag them into a plain-text file,
and receive a **prioritized morning brief** each day.

## 2. Why this design
- My desktop PC gets turned off when not in use, so the notes + AI must live on my
  **always-on home server** instead of my PC.
- Want it self-hosted, private, and free to run (no paid API, no cloud LLM).

## 3. Server hardware
- CPU: Intel i7-8700 (6c/12t)
- GPU: NVIDIA GeForce GTX 1080, 8GB VRAM
- RAM: 24GB DDR4
- Virtualization: **Proxmox** (type-1 hypervisor)
- Verdict: comfortably runs a local 7-8B model fully on the GPU. Morning brief is a
  once-a-day batch job, so speed is not critical.

## 4. Architecture (high level)
```
Proxmox host
   └── LXC container (GPU shared in from host)
         ├── Ollama service        -> local LLM on the GPU (localhost:11434)
         ├── bot.py (systemd svc)  -> always-running Telegram listener
         ├── morning_brief.py      -> run once/day by cron
         └── notes.txt             -> single source of truth
```
Telegram's cloud is only the **transport** between my phone and the scripts. All
thinking (LLM) and storage (notes.txt) happen **locally** in the LXC.

## 5. Components (all inside the LXC)
1. **Ollama** — runs the model (`qwen2.5:7b` or `llama3.1:8b`), listens on localhost:11434.
2. **bot.py** — long-running service. Holds the Telegram bot token; receives my messages;
   asks Ollama to tag/format them; appends to notes.txt; replies to confirm.
3. **morning_brief.py** — triggered by cron (~7 AM). Reads notes.txt; asks Ollama to build
   the prioritized brief; sends it to me via Telegram; then exits.
4. **notes.txt** — the plain-text notes file (format in section 8).

Keep bot.py and morning_brief.py as **two separate scripts** for the MVP (one service,
one cron job) — easier to build and debug than one combined script.

## 6. Data flows
**Capture (all day):**
Phone message -> Telegram cloud -> bot.py pulls it -> Ollama tags it -> append to notes.txt
-> bot.py replies "Added to TODO [quick] [~20m]".

**Morning brief (once/day):**
cron 7AM -> morning_brief.py reads notes.txt -> Ollama prioritizes -> Telegram -> phone.

## 7. Telegram specifics
- **Free.** Bot API has no cost, no card, no billing. Only cost = server electricity.
- Need **one free Telegram account** (my own). Create the bot via **@BotFather**, which
  gives a **bot token** the scripts use.
- Scripts connect **outbound** to Telegram (long-polling) -> **no port forwarding, no public
  IP, no reverse proxy** needed. Big self-hosting headache avoided.
- Rate limit ~30 msg/sec — irrelevant for personal use.
- **Privacy caveat:** bot messages are NOT end-to-end encrypted (encrypted in transit and
  at rest on Telegram servers, but Telegram could technically access the text). notes.txt
  and the AI stay 100% local; only the text I send/receive transits Telegram. Fine for
  everyday todos; for truly sensitive notes, consider the Syncthing alternative (section 11).

## 8. notes.txt format & tagging conventions (the AI must replicate this style)
Plain text, human-readable, NOT markdown. Sections:
`INBOX`, `TODO`, `SCHEDULING`, `PROJECTS & IDEAS`, `DONE / ARCHIVE`.

Task line format:
```
[ ] YYYY-MM-DD  <task text>   [effort: quick|medium|deep]   [time: ~15m|~1h|~half-day]
```
- **effort** = focus/brainpower needed: quick | medium | deep
- **time** = duration estimate (freeform, e.g. ~15m, ~1h, ~half-day)
- **Multi-session** (big tasks): `[time: multi-session, Xh each]` on the headline, with
  indented sub-checkboxes `[ ] Session N (Xh) - <focus>`. Parent done when all sessions checked.
- **Priority** (time-sensitive): `[PRIORITY: <reason/deadline>]`. Always convert relative
  timing to absolute dates. Can include escalation, e.g.
  `[PRIORITY: MEDIUM, due 2026-07-20; escalate to HIGH if not done by 2026-07-13]`.
- Completed: mark `[x]`; move to DONE/ARCHIVE.

## 9. Morning brief format (target output)
Grouped, priority-first. Example shape:
- Header line: N open tasks, count time-sensitive, count quick wins, count deep projects.
- 🔴 Do first — time-sensitive (with countdowns / escalation)
- ⚡ Quick wins — sorted so they match spare pockets of time
- 🟡 Small block needed (medium effort)
- 🔵 Deep focus — multi-session, show progress (e.g. 0/3 sessions)
- 💡 Suggestions: "if you only have 30 min…" / "if you have a focused afternoon…"

## 10. Delivery
- Primary: **Telegram** (same bot that captures notes).
- Optional backup/alt: email (SMTP / Gmail app password) or ntfy push. Not needed for MVP.

## 11. Open decisions (decide before/while building)
- **Capture method:** Telegram bot (conversational, leaning this way) vs Syncthing (plain
  synced notes.txt, fully local, more private, less conversational).
- **Build approach:** Claude writes code here to deploy manually, OR run Claude Code
  *on the server* and build/debug directly there (preferred — faster iteration).
- **Docker:** skip for MVP (run natively in the LXC). If added later, prefer Docker in a
  **VM** over Docker-in-LXC (nested GPU passthrough is fiddly).

## 12. Proxmox / deployment notes
- Don't run apps on the Proxmox host directly — use a VM or LXC.
- **Recommended: LXC + native (no Docker)** with the GPU **shared** into the container
  (bind /dev/nvidia* devices). Lightweight, Proxmox-idiomatic, GPU stays reusable.
- Alternative: VM with full PCIe GPU passthrough (stronger isolation, but monopolizes GPU).
- Avoid Docker-inside-LXC-with-GPU for the MVP (nested passthrough = troubleshooting time sink).

## 13. MVP scope & estimate
Minimum viable: text the bot "add to notes…", local LLM tags + saves to notes.txt, and a
daily morning brief is sent.
- Estimate: **~5-7 sessions** (1.5h each) with Claude writing the code.
- Faster because: no networking setup (outbound polling), Claude writes the scripts.
- Could stretch if: first-time Ollama/GPU driver setup, or insisting on Docker up front.

## 14. Suggested build sequence
1. **[DONE 2026-07-11] Session 1 — Foundation:** create LXC, share GPU in, install Ollama, `ollama pull
   qwen2.5:7b`, confirm GPU inference works.
2. **Session 2 — Telegram:** Create the bot via BotFather, save the token.
3. **Session 3 — Capture loop:** write bot.py (receive -> Ollama tag -> append to notes.txt
   -> reply). Run as a systemd service. Test end-to-end from phone.
4. **Session 4 — Connect:** Connect phone to server LXC. Test end-to-end from phone.
5. **Session 5 — Morning brief:** write morning_brief.py (read -> Ollama prioritize -> send),
   add cron at 7 AM, test. Polish tagging reliability.

## 15. Tech stack summary
- Proxmox LXC (Debian/Ubuntu) with shared NVIDIA GPU
- Ollama + qwen2.5:7b (or llama3.1:8b)
- Python: `python-telegram-bot` for the bot, `requests`/`ollama` client for the model
- systemd (keep bot.py alive) + cron (morning brief)
- notes.txt as the datastore (consider a timestamped backup copy on each write so a bad
  LLM parse can never lose a note)
