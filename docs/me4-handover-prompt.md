# ME4 Mini-RAG — Handover Brief for Codex

Copy everything below the line into Codex's first message.

---

You are taking over ME4 (the final machine exercise of AI 231) from a prior
agent (Hermes). The system exists, works, and has specific conventions. Read
this fully before proposing changes. Deadline: **Dec 5 2026, Sat, 2:00 PM**.
Today is Nov 28.

## 1. The assignment (prof's spec, verbatim requirements)

Same as ME3 (a voice agent), but answers must be based on facts found in
**reference documents**. On checking day you get a **zip of documents in
mixed formats** (Office, Markdown, PDF, CSV…). The agent must answer queries
from those documents — answers may combine one or more documents plus
external sources such as the web. Multimodal RAG (tables, charts, page
images) is explicitly in scope per the reference tutorials the student
studied: harishneel1's langchain-course, langgraph, perplexity_2.0,
rag-for-beginners, multi-modal-rag-pipeline (Unstructured.io), llm_fundamentals,
vectorless-rag.

## 2. The benchmark (hard requirement — read its SPEC first)

Repo: https://github.com/airimonda/me4-rag-bench (clone it; read README.md and
SPEC.md fully). Key contract, already verified from the SPEC:

- Your RAG system runs on the **Pi** behind an **HTTP adapter** on
  `127.0.0.1:8000` with 4 endpoints: `GET /health`, `POST /ingest`
  (page `.md` + `.png` folders, up to 60 min), `POST /retrieve`
  (return page ids best-first, k=10), `POST /answer` with three modes:
  `e2e` (own retrieval), `gold` (answer only from given pages — no search),
  `web` (5 local HTML files, must say "I don't know" / "invalid question"
  when appropriate — no internet).
- Rules that cost points: return **page ids** not chunk ids; **stream**
  answers (SSE) so TTFT is real; keep answers short (CRAG wrong = −1,
  "I don't know" = 0); route LLM calls through the token proxy
  (`127.0.0.1:8790/v1`, OpenAI-compatible) or cost shows "not measured";
  limits: 120 s/answer, 30 s/retrieval; keep the adapter in tmux.
- Datasets: ViDoRe V3 (hr 318q/1110p, cs 215q/1360p — page images + markdown),
  CRAG task-1 (1,335 questions × 5 local HTML pages). Retrieval layer scored
  with nDCG@10/Recall@10; generation layers with judge models via OpenRouter.
- Template exists: `examples/adapter_template.py`; reference:
  `crb baseline` (BM25 + one model call). Dev pack for offline tests.
- Install: `bash scripts/install_pi.sh` on the Pi, `crb fetch` (~1.2 GB),
  `OPENROUTER_API_KEY` in `~/.config/crb/env`, laptop-side `pip install -e .`
  + `crb remote` to drive runs.

## 3. Existing system (do NOT rebuild; integrate)

Architecture (all on 192.168.5.x LAN, verified working):

- **Pi 4 (192.168.5.12, user `aldwinrpi4`)** — the voice agent. Pipecat
  1.13 pipeline: JV801P USB speakerphone → Silero VAD → Deepgram cloud STT
  (whisper-large-v3-turbo on Jetson as fallback option) → two-brain router
  (Laya v2 classifier on Jetson, τ=0.85/gap=0.05, 9 groups) → local tools via
  MCP or escalation to GLM-4.x via OpenRouter (model config: `z-ai/glm`
  family) → Qwen3-TTS "Aiden" on DGX via SSH tunnel (`127.0.0.1:18002`).
- **Jetson Orin 8GB (192.168.5.11, user `aldwin`)** — whisper :8090, Llama
  3.2 3B :8084 (OpenAI-compatible, llama.cpp, ~0.15 s idle), Laya :8083
  (fp16 CUDA), and the durable **state worker over SSH** (`voice-agent-state`
  forced command, `vcm_state.py JetsonStateStore`) holding
  reminders/timers/alarms/device_state in SQLite (`synchronous=FULL`).
  GPU is shared: 3B latency goes 0.15 s → 10 s under concurrent load
  (measured). Never put new blocking inference on the hot path; defer to
  idle (see `SUMMARY_DELAY_S` pattern in `orchestration.py`).
- **ThinkPad WSL2 (192.168.5.10)** — runs Hermes agent + Codex; music
  playback target (RTP).
- **DGX (10.153.60.233)** — reachable from Pi only through SHARC VPN
  (OpenVPN, profile `~/SHARCHPC_profile.ovpn`). The VPN pool (192.168.100.x/22)
  **collides with the home LAN subnet** — the startup script
  (`~/voice-agent/me3-start.sh`) filters pushed routes and pins
  `10.153.60.0/24 dev tun0`. Do not "simplify" this away; it is load-bearing.
- **Known pitfalls (all measured, all real):** Wi-Fi drops bursts (37% loss
  episodes) that kill Deepgram's WS (NET-0001 ×3 → STT marked unusable, bot
  deaf until restart). AEC (module-echo-cancel webrtc) cancels bot TTS only;
  music through the speakerphone leaks into the mic and pollutes ASR.
  First-turn lazy-init cost is pre-warmed (`PREWARM=1` in
  `~/.config/voice-agent/deepgram-test.env` fires get_time + list_reminders
  at boot).

## 4. Memory layer already built (ME4 foundation — reuse it)

Branch `memory-layer` of the repo (see §5). Three commits, all live-deployed:

- `memory_store.py` — SQLite+FTS5 fact store (`remember`/`recall`/`forget`,
  500-fact cap) exposed as MCP tools; GLM has system-prompt policy to use it.
- `turn_memory.py` — per-turn summary writer (`turns` table in the same DB,
  5000-row cap, WAL) with deferred 3B summaries (`SUMMARY_DELAY_S=4`,
  skip-if-newer-turn). Env-gated `TURN_MEMORY=1`.
- `orchestration.py` — GLM restatement-first system rule; fast-path ack was
  **tried and reverted** (measured 0.9 s tax on 0.13 s tool turns). Do not
  re-add spoken preambles to sub-second paths.
- The RAG layer ME4 needs = a **reader** over ingested documents. The natural
  shape: documents → ingestion pipeline → index → retrieval tool exposed to
  GLM (`search_documents`) + adapter endpoints for the benchmark. Both the
  voice agent and the benchmark adapter should call the **same** retrieval
  core. Keep `facts`/`turns` tables untouched; new tables or a separate DB.

## 5. Where things live (repos, paths, conventions)

- **Code repo:** `aaf-ai231-me3` on GitHub (user awifresnido), local checkout
  at `/opt/data/projects/me3` (ThinkPad WSL2 = `/home/aldlinux/.hermes/projects/me3`
  from host paths). Branch **`memory-layer`** is current work
  (HEAD `49ac43d` + the pre-warm commit). `pi/` holds the deployed bot code
  (`bot.py`, `orchestration.py`, `backchannel.py`, `turn_memory.py`,
  `mcp_servers/`, etc.). `patches/` holds idempotent deploy patchers.
  `docs/memory-layer-design.md` is the phased design (Phases 1–3 done; Phase 4
  RAG reader is what ME4 turns into the full document-QA layer).
- **Deployment model:** the Pi's `~/voice-agent` is the live tree (no git on
  the Pi — Pi has no git installed). Changes go: edit in repo `pi/` → patch
  script or scp → restart `systemctl --user restart me3-local-audio.service`
  → check `~/voice-agent/me3-local-audio.log`. Backups are `.bak-*` siblings.
  Env toggles live in `~/.config/voice-agent/deepgram-test.env`
  (TURN_MEMORY, PROGRESS_NARRATION, SUMMARY_DELAY_S, PREWARM, ACK_RESTATEMENT=0).
- **Diagnostics:** bot writes JSONL to `/dev/shm/voice-agent-diagnostics/<run>/`
  (turn events, timings, classifier results). Filter `event=="turn_event"`
  before parsing. Benchmark adapter should add its own log lines but must not
  break this format.
- **Timing baselines (Pi→answers):** Laya classify 0.11 s; MCP tool RPC
  11–27 ms; Jetson state RPC ~0.8 s first connect then fast; GLM TTFB
  1.2–1.8 s; TTS first audio 0.3–0.5 s. Clean tool turn: ~1 s. E2E GLM turn:
  3–7 s.

## 6. Hand-back protocol (so the next agent can resume exactly here)

Maintain a single file: **`docs/me4-handoff-log.md`** on branch
`memory-layer`, appended after every work session:

1. **State snapshot** — what exists now (modules, endpoints, tables, env
   flags), what changed this session (files + commit hashes).
2. **Decisions & measurements** — anything tried and its numbers, especially
   failures/reverts (the project's convention: record failed variants so they
   are not re-tried).
3. **Open items** — next actions ranked, each with enough context to start
   without re-reading code (file, function, line anchor).
4. **Verification commands** — exact commands to check the current state
   (curl the adapter endpoints, sqlite queries, log greps).

Also required at hand-back time:

- All work committed on `memory-layer` (no uncommitted diffs); the Pi's
  running tree must match the repo state (note any drift explicitly).
- `docs/me4-handoff-log.md` updated as the FIRST thing, not an afterthought.
- One-line summary at the end of the final message: current HEAD hash, adapter
  status (working/endpoint matrix), benchmark smoke status, and the top 3
  open items.

## 7. Working rules (non-negotiable, earned the hard way)

- One variable per experiment; revert to last-known-good on regression.
- Never hand-edit live config without a backup; env flags gate every feature.
- Latency is a feature: sub-second tool paths stay sub-second; document any
  change that adds >100 ms to vad_stop→first-audio.
- GPU/GPU-shared calls: measure before and after; no concurrent inference on
  the Jetson 3B while the router path may run.
- Privacy: transcripts are never persisted; summaries only.
- Verify by logs, not by assumption: every claim about behavior needs a
  timing/log line or a SQL row behind it.

## 8. Suggested plan skeleton (adapt freely, but keep the adapter first)

1. Clone me4-rag-bench on the Pi; install; `crb fetch --dev`; run
   `crb baseline` once to see the report shape end-to-end.
2. Build the adapter against `examples/adapter_template.py` with the
   baseline (BM25 + GLM) — get `crb check` green early.
3. Ingestion layer for mixed formats (Office/PDF/MD/CSV) — Unstructured or
   lighter; produce page-level text (+ images where meaningful).
4. Retrieval core: start BM25 (FTS5 already on the Pi), add vector/hybrid if
   time allows; expose `search_documents` as an MCP tool so the voice path
   gains RAG for free.
5. Wire the voice agent: route "document questions" through GLM with the
   retrieval tool; keep everything else unchanged.
6. Benchmark runs: `--smoke`, then full; iterate on the layered diagnosis.
7. Web layer (CRAG): no-internet answering from 5 pages; "I don't know" /
   "invalid question" discipline.
8. Leave ≥2 days before the deadline for full runs and demo-day rehearsal.

Final deliverable checks happen on the Pi; keep everything reproducible from
the repo + handoff log.
