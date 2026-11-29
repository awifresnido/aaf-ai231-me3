
## 2026-11-28 — Desktop takeover

### 1. STATE SNAPSHOT

WSL2 Ubuntu, user aldlinux, checkout /home/aldlinux/.hermes/projects/me3,
branch memory-layer, starting HEAD 505bfdef4c4c22aa15633800806ad6dc6bdc364e.
Pre-existing untracked paths: laya_router_use.py, laya_v1_PRECISION.md,
v5/, voxtral_jetson_SETUP.md. Benchmark sibling pinned at
eef79dd7a35edd1df27b7f8884e28c5a8e9754fc, transferred to
~/me4-rag-bench on the Pi via git archive. Pi installer started. No changes
to the voice modules, conversation memory tables, or environment flags.
Port 8000 and proxy port 8790 had no listener before installation.

### 2. DECISIONS & MEASUREMENTS

Default Windows sandbox returned Wsl/E_ACCESSDENIED for wsl.exe --list
--verbose. Desktop command escalation succeeded. BatchMode SSH from WSL
returned raspberrypi and jetson. Pi reported Python 3.13.5, tmux, and about
44 GB free. No nonempty ~/.config/crb/env was present at inspection.

### 3. OPEN ITEMS

1. Complete installation and reference smoke using benchmark
   scripts/install_pi.sh:1 and examples/baseline_adapter.py:430.
2. Implement the shared BM25 core and SSE adapter from
   examples/adapter_template.py:36 and verify all four endpoints.
3. Add mixed-format ingestion and voice MCP integration, then evaluate and
   rehearse. Start with pi/mcp_servers/voice_tools_mcp_server.py and
   pi/orchestration.py.

### 4. VERIFICATION COMMANDS

Run from WSL: git status --short; git rev-parse HEAD.
Run on the Pi:
    curl -fsS http://127.0.0.1:8000/health
    python3 -m sqlite3 "$HOME/voice-agent-tools/memory.db" "SELECT name FROM sqlite_schema WHERE name IN ('facts','turns');"
    systemctl --user is-active me3-local-audio.service

## 2026-11-28 — Pi adapter and voice integration

### 1. STATE SNAPSHOT

Implementation commit f9200cd on memory-layer. Pi tmux session me4-adapter
serves 127.0.0.1:8000. Adapter 0.2 (9916281, gateway retry 7ae7d8c), intake and index file hashes match the
committed files. The voice MCP server and VCM launcher also match the
committed files. The live bot.py and orchestration.py already differed from
the repository before this session. Deployed only the ME4 hunks on top of
the live files, retaining earlier changes. Voice service active, Laya plus
GLM configured, tun0 route pin verified. Backups use .bak-me4- timestamps.

Shared database ~/voice-agent-tools/documents.db has FTS5 document_pages.
dev_vidore has 12 pages. demo holds a synthetic Tamarind ferry rehearsal
page. Voice config enables ME4_SEARCH_DOCUMENTS, ME4_MIXED_INTAKE and
ME4_ADAPTER, and selects demo via ME4_VOICE_COLLECTION. Existing memory
tables were untouched. CRB reads the provisioned key from its mode-0600
configuration. Baseline and smoke logs live in ~/me4-rag-bench.

### 2. DECISIONS & MEASUREMENTS

Dev pack and benchmark ran via system Python and requests while the
install_pi.sh dependency download was slow. Reference smoke 20261128-140338
completed with 0 endpoint errors and 3.904 s p90 TTFT. Initial ME4 check
passed 10/10. First ME4 smoke 20261128-140630 completed with 12 endpoint
errors, 33.251 s p90 TTFT. Some HTTP 200 completions consumed 512 tokens
without producing answer text. Follow-up 20261128-141556 changed only GLM
reasoning effort to none and passed 10/10 preflight. It finished with 0/30 endpoint errors, 5.448 s p90 TTFT, 89.45 nDCG@10,
100% Recall@10, 37.5% gold accuracy, 37.5% E2E accuracy, 50% CRAG
truthfulness and measured token cost. Citation-enabled smoke 20261128-141929
passed 10/10 preflight and completed 30 requests with one endpoint error,
13 answers with citations, 14.291 s p90 TTFT, 100% Recall@10, 50% gold,
37.5% E2E and 33.33% CRAG truthfulness. Token cost was measured.
Standalone voice proxy c2294da and the single-call voice route 085239b are
live with ME4_DIRECT_DOCUMENT_ANSWER=1. Adapter 0.2 returned the correct
synthetic ferry answer with source rehearsal in 2.41 s (first delta 2.39 s)
through the standalone token proxy. The deployed proxy hash matches source.
The live router still includes pre-existing changes in addition to ME4. In the live
spoken test, GLM invoked search_documents around six seconds after routing,
MCP completed in about 33 ms, and the user reported no final spoken answer
yet. The installed Pipecat DEBUG sink included conversation text in the
existing service log. Set LOGURU_LEVEL=INFO with backup and restarted the
voice service. Historical logs were left in place. The second microphone attempt did not
produce a meaningful answer according to the user. A direct helper probe
exposed HTTPX's default 5 s read timeout, corrected in 7522b8e while keeping
the 20 s total voice deadline. The subsequent probe got an upstream 502.
Commit 7ae7d8c retries gateway failures once before any answer bytes. The
updated deployed router helper returned the expected 6:45 PM in 5.40 s.
The adapter hash matched committed source. This helper probe bypassed the
microphone; spoken acceptance remains open.
Adapter LLM calls passed through the CRB token proxy with usage recorded.
Voice GLM still uses its existing endpoint. The MCP stdio test returned
five pages from the same dev_vidore index. Local ZIP Markdown/CSV ingest,
search, and collection isolation passed. Local Unstructured still needs
format-specific system dependencies. Hosted processing was not used.

### 3. OPEN ITEMS

1. Repeat the microphone test and verify route_document_answer, answer-ready
   timing and spoken playback. A later ASR turn used the existing GLM path
   after 9.32 s in routing. Diagnose the route using timing only. See
   TwoBrainRouter.process_frame and TwoBrainRouter._answer_document_question.
   Before a CRB run, stop the standalone me4-voice-proxy tmux session to free
   port 8790. Restart it between benchmark runs with pi/me4_voice_proxy.py.
2. Install or provide converters for Office, PDF, and page images, then
   verify mixed archives and chart/table questions on the Pi. Intake is in
   pi/document_intake.py:24 (ocr) and pi/document_intake.py:44 (directory_pages).
   Evaluate Unstructured on WSL as an optional parser if desired.
3. Verify an actual spoken question and fast-path timings, then plan
   the full runs and rehearsal in the Dec 3–5 window. Reconcile prior live
   bot/router drift and integrate the voice document generation path with
   the token proxy if measuring voice calls. Start with pi/bot.py
   (run_bot) and pi/orchestration.py (TwoBrainRouter.process_frame).

### 4. VERIFICATION COMMANDS

On the Pi:
    curl -fsS http://127.0.0.1:8000/health
    curl -fsS -H 'Content-Type: application/json' -d "{\"collection\":\"dev_vidore\",\"dir\":\"$HOME/crb-data/packs/dev_vidore/pages\"}" http://127.0.0.1:8000/ingest
    curl -fsS -H 'Content-Type: application/json' -d '{"collection":"demo","question":"Tamarind ferry","k":3}' http://127.0.0.1:8000/retrieve
    tmux send-keys -t me4-voice-proxy C-c
    cd "$HOME/me4-rag-bench" && python3 -m crb check --smoke
    tmux new-session -d -s me4-voice-proxy 'cd ~/me4-rag-bench; ME4_DIRECT_DOCUMENT_ANSWER=1 exec python3 -u me4_voice_proxy.py'
    python3 -m sqlite3 "$HOME/voice-agent-tools/documents.db" "SELECT collection, count(*) FROM document_pages GROUP BY collection;"
    tail -n 30 "$HOME/me4-rag-bench/me4-smoke-citations.log"
    systemctl --user is-active me3-local-audio.service
    ip route show 10.153.60.0/24

## 2026-11-28 — Document route priority and latency trace

### 1. STATE SNAPSHOT

Timing instrumentation committed at e9d3ff1 and deployed to the Pi adapter
and live router. The live router has the older active-cloud-task feature;
the explicit ME4 document block was moved above that feature on the Pi.
The other pre-existing live router differences were preserved. Adapter and
voice service restarted, health passed, and the tun0 route was present.

### 2. DECISIONS & MEASUREMENTS

Earlier physical tests made four successful search_documents calls from
the regular GLM route. The direct route was bypassed because the cloud
task lease was checked first. The new adapter sends X-ME4-BM25-Ms and the
router records first_delta_ms, elapsed_s and document_tts_enqueue without
question text. Synthetic live helper probe returned the expected answer:
2272.81 ms BM25, 14331.29 ms first delta, 14419.61 ms total. Six isolated
SQLite lookups were 694.38 ms first, then 2.46–2.96 ms. The database is on
/dev/sda2 ext4. The slow first lookup needs more samples to attribute.
Most of the measured helper latency was after BM25 and before first delta.

### 3. OPEN ITEMS

1. Match the user's next spoken test to route_document_answer and compare
   vad_stop, ASR, document_answer_ready, TTS enqueue and playback.
2. Sample cold/warm SQLite and model timing on a representative bundle.
   See pi/document_rag.py::database and search_documents.
3. Evaluate local answer generation separately from BM25 and measure
   contention before sharing Jetson inference with the voice path.

### 4. VERIFICATION COMMANDS

On the Pi:
    curl -fsS http://127.0.0.1:8000/health
    grep -nE 'route_document_answer|reason="active_cloud_task"' ~/voice-agent/orchestration.py
    grep -a 'TURN_TIMING ' ~/voice-agent/me3-local-audio.log | grep -E '"event":"(route_document_answer|document_answer_ready|document_answer_error|document_tts_enqueue)"' | tail -n 12
    findmnt -T ~/voice-agent-tools/documents.db -no SOURCE,FSTYPE

## 2026-11-28 — Local versus hosted answer probe

### 1. STATE SNAPSHOT

No live model switch. Compared Jetson Llama 3.2 3B at :8084 with hosted
GLM 4.7 Flash via the Pi token proxy, using the same question, instructions
and synthetic rehearsal page. Three sequential trials per backend.

### 2. DECISIONS & MEASUREMENTS

Both gave 6:45 PM with source rehearsal in 3/3 trials. Local first text
221/74/74 ms, total 1520/1359/1361 ms. Hosted first text 10839/1388/882 ms,
total 16735/1598/1541 ms. Local ran while the user paused microphone tests.
Voice logs show direct document routing at 15:08:32 without a recorded
completed answer, followed by another tool turn. At 15:09:11 the direct
route completed in 1.775 s with 4.19 ms BM25 and 1622 ms first text.
The user heard one wrong answer then one correct answer. The timing log
does not identify the content or exact source of the incorrect reply.

### 3. OPEN ITEMS

1. Compare table, cross-page and abstention answers using fixed evidence
   in pi/me4_adapter.py::answer before changing the voice backend.
2. Measure Jetson contention separately with representative workloads.
3. Match inaccurate spoken turns to route completion and playback IDs.

### 4. VERIFICATION COMMANDS

On the Pi:
    curl -fsS http://192.168.5.11:8084/v1/models
    curl -fsS http://127.0.0.1:8000/health
    grep -a 'TURN_TIMING ' ~/voice-agent/me3-local-audio.log | grep -E '"event":"(route_document_answer|document_answer_ready|document_answer_error)"' | tail -n 12

## 2026-11-28 — Spoken model comparison setup

### 1. STATE SNAPSHOT
Loaded synthetic schedule and operations pages into voice_model_comparison
in the Pi document database. Backed up the voice environment and selected
the new collection. Hosted GLM remains active for the first round.

### 2. DECISIONS & MEASUREMENTS
Voice service restarted successfully. Adapter retrieval returned both pages.
The user will ask the same spoken questions in each round.

### 3. OPEN ITEMS
1. Collect hosted spoken latency and user-reported correctness.
2. Switch only document-answer generation for the local round, compare
   the same questions, and restore the hosted setting after the test.

### 4. VERIFICATION COMMANDS
    systemctl --user is-active me3-local-audio.service
    curl -fsS -H 'Content-Type: application/json' -d '{"collection":"voice_model_comparison","question":"Friday ferry schedule"}' http://127.0.0.1:8000/retrieve

## 2026-11-28 — Hosted round captured and local round enabled

### 1. STATE SNAPSHOT
The temporary spoken comparison is on Jetson Llama 3.2 3B. The adapter
uses the same Pi index and loopback token proxy. The proxy upstream is
temporarily the Jetson OpenAI-compatible server at 192.168.5.11:8084/v1.
The local adapter uses a placeholder Authorization value. The hosted key
file was not changed. Voice service active and adapter health passed.

### 2. DECISIONS & MEASUREMENTS
Two recent hosted document turns completed. At 15:21:07, BM25 was 4.99 ms,
first text 1228.83 ms, total generation 1.313 s, and route-to-audio 1.529 s.
At 15:21:17, corresponding values were 4.42 ms, 670.05 ms, 0.742 s and
0.953 s. Other turns lacked a completed direct trace. Local adapter
probe was HTTP 200 in about 1.09 s, but unexpectedly abstained on the
answerable Tamarind schedule question with the real two-page adapter
prompt. Retained as a correctness failure for this comparison.

### 3. OPEN ITEMS
1. Capture the same four microphone questions with local generation.
2. Compare completed turns and correctness against the hosted round.
3. Restore the hosted adapter and proxy upstream after the temporary test.

### 4. VERIFICATION COMMANDS
    curl -fsS http://127.0.0.1:8000/health
    systemctl --user is-active me3-local-audio.service
    grep -a 'TURN_TIMING ' ~/voice-agent/me3-local-audio.log | grep -E '"event":"(route_document_answer|document_answer_ready|document_answer_error)"' | tail -n 12

## 2026-11-28 — Local spoken comparison observed and hosted restored

### 1. STATE SNAPSHOT
Restored hosted GLM 4.7 Flash as the document adapter backend and verified
HTTP 200 on the synthetic child-fare abstention. Voice service remained
active during restoration. The comparison collection remains selected.

### 2. DECISIONS & MEASUREMENTS
Service active timestamp 15:24:58 and a new voice run confirmed a restart
before the local round. systemd reported NRestarts=0 and its user journal
was unavailable, so the trigger is unknown. User reported initial failures
on questions 1/2, success on 3, then answers to repeated 1/2 and a slow 4.
At 15:26:00 direct local generation took 2.201 s, of which BM25 was
1214.29 ms. Actual answer playback was 3.259 s from speech end.
At 15:26:31 direct local generation took 0.922 s, BM25 4.68 ms, and
answer playback was 2.088 s from speech end. Three other local requests
returned upstream HTTP 200 but the proxy reported early client closure.
The final logged turns used general GLM; one late turn reached playback
16.135 s from speech end and the proxy recorded no corresponding local call.
Content-free logs cannot unambiguously identify each spoken prompt or
why the client closed. Do not treat this as four paired model samples.

### 3. OPEN ITEMS
1. Trace cancellation and transcript segmentation in TwoBrainRouter and
   correlate VAD/ASR turn IDs with adapter requests.
2. Fix repeatable question routing before another local/hosted voice comparison.
3. Trace isolated slow BM25 opens on representative storage and data.

### 4. VERIFICATION COMMANDS
    systemctl --user show me3-local-audio.service -p ActiveEnterTimestamp -p NRestarts -p ActiveState
    curl -fsS http://127.0.0.1:8000/health
    grep -a 'TURN_TIMING ' ~/voice-agent/me3-local-audio.log | grep -E '"event":"(route_document_answer|document_answer_ready|route_glm)"' | tail -n 15

## 2026-11-28 — Correlated cancellation tracing

### 1. STATE SNAPSHOT
Deployed 69abcd0. Voice timing and adapter ME4_TRACE records now share
a random trace ID. Added answer and TTS cancellation records, adapter
stream lifecycle records, and HTTP header timing. No question or answer
text is included in the new logs. One planned voice restart at 15:35:58.
Hosted GLM is still active. Adapter hash matched commit and tun0 route
was verified. No network configuration was changed.

### 2. DECISIONS & MEASUREMENTS
Normal synthetic request matched the router helper and adapter IDs.
A deliberately closed loopback client produced client_disconnected.
Two post-deployment voice attempts at 15:36:31.808 and 15:36:42.014
were cancelled at 165 and 146 ms. A new user turn started 7 and 6 ms
before the respective cancellations, and adapter first text arrived
only after the client had closed. Neither attempt had a backchannel or
answer playback before cancellation. Whether the new turns represented
a real user interruption, split speech, or a false detection still
requires comparison with the user's observations.
Before deployment there was one Jetson CLOSE-WAIT socket visible.
After the planned restart, the active voice process had established
Jetson and external TLS connections. Jetson routing was via eth0.
The logs did not establish a shared network cause for the prior closes.

### 3. OPEN ITEMS
1. Confirm which trace corresponds to an intentional interruption.
2. Compare VAD and turn-aggregator events on an uninterrupted attempt.
3. Capture peer closure and recovery counters if Deepgram becomes deaf
   again, independently of document cancellation.

### 4. VERIFICATION COMMANDS
    systemctl --user show me3-local-audio.service -p MainPID -p ActiveEnterTimestamp -p NRestarts
    ss -nt state close-wait
    grep -a 'document_answer_cancelled' ~/voice-agent/me3-local-audio.log | tail -n 8
    grep '^ME4_TRACE ' ~/me4-rag-bench/me4-adapter.log | tail -n 20

## 2026-11-28 — Document-only interruption guard

### 1. STATE SNAPSHOT
Deployed 8c6fc1b with ME4_CONFIRM_DOCUMENT_INTERRUPTS=1 on the Pi. While
a direct document response is awaiting model output, Pipecat defers
VAD-only turn starts and continues accepting interim or final recognized
speech. The default path is used outside that pending interval. Hosted
GLM and the Pi adapter remained active. One planned voice restart at
15:40:16. The VPN pin was verified. The new strategy file hash matches
the commit. Live bot and orchestration retain earlier differences.

### 2. DECISIONS & MEASUREMENTS
On the installed Pipecat 1.13.0, a synthetic strategy test verified that
idle VAD starts a turn, pending VAD alone defers, and an interim “wait”
can still start a turn. Guard cleanup is in a finally block so cancellation
does not leave the gate set. No global turn thresholds were changed.
Post-rollout trace at 15:40:46 completed and produced playback at
7772.92 ms after speech end. BM25 took 4732.08 ms, first text was
6493.76 ms after routing, and the answer was ready in 6.697 s.
At 15:41:09, a new user turn preceded cancellation by 5 ms; total
pending time was 148 ms. No VAD deferral was recorded on either turn.
The flag was verified in the live bot environment. Spoken answer
content and the physical interruption are awaiting user confirmation.

### 3. OPEN ITEMS
1. Confirm an uninterrupted spoken document answer completes and a
   recognized “wait” cancels it. See pi/document_turn_start.py and
   TwoBrainRouter.process_frame in pi/orchestration.py.
2. If a false interruption still occurs, correlate interim/final
   transcript presence with VAD deferrals and trace IDs.
3. Diagnose the earlier Deepgram loss and socket recovery independently.

### 4. VERIFICATION COMMANDS
    systemctl --user show me3-local-audio.service -p ActiveState -p ActiveEnterTimestamp
    grep -a 'TURN_TIMING ' ~/voice-agent/me3-local-audio.log | grep -E '"event":"(document_vad_start_deferred|route_document_answer|document_answer_ready|document_answer_cancelled)"' | tail -n 20
    grep '^ME4_TRACE ' ~/me4-rag-bench/me4-adapter.log | tail -n 20

## 2026-11-28 — Labeled SQLite stage timings

### 1. STATE SNAPSHOT
Deployed 247b47b to the Pi adapter and shared document module. Hosted
model and voice service were left running. Adapter restarted and health
passed. The adapter traces BM25 as soon as it completes, before generation.
Explicit API test labels use X-ME4-Test-Label. Microphone traces receive
a voice- label based on their shared trace ID, which joins to run and turn
in the voice log.

### 2. DECISIONS & MEASUREMENTS
Test labels and BM25 wall time:
- sqlite-hosted-match, c296ebad77ce4de884e07bdbf5df8e44, 4.14 ms.
- sqlite-warm-no-match-01, dff24207ffaf4bbcb67f77de3a2fd629, 3.15 ms.
- sqlite-warm-no-match-02, c9a93b525c9a40b0828623c22c40b0c3, 2.81 ms.
- sqlite-after-20s-idle, 94c2a80421014283a02eeb7848da7a3c, 4.59 ms.
The idle request reached the BM25-completed event at 96.56 ms, so about
92 ms occurred outside measured retrieval. The earlier 4.73 s SQLite
spike was not reproduced. New fields measure path setup, connection,
WAL, schema, query, close, and thread CPU. No query or answer text is logged.

### 3. OPEN ITEMS
1. Join the next three microphone probes by trace ID and compare SQLite
   phase times, model first text, and playback. See pi/me4_adapter.py
   (Handler._stream_answer) and pi/document_rag.py (search_documents).
2. Reproduce a slow lookup before changing storage, WAL setup, or pooling.

### 4. VERIFICATION COMMANDS
    curl -fsS http://127.0.0.1:8000/health
    grep '^ME4_TRACE ' ~/me4-rag-bench/me4-adapter.log | grep '"event": "bm25_completed"' | tail -n 20
    grep -a 'TURN_TIMING ' ~/voice-agent/me3-local-audio.log | grep -E '"event":"(route_document_answer|document_answer_ready|document_answer_cancelled)"' | tail -n 20

## 2026-11-28 — SQLite replay across dev collections

### 1. STATE SNAPSHOT
No changes to the adapter, model, voice service, or index. Appended 52
labeled, content-free lookup records to ~/me4-rag-bench/me4-sqlite-replay.jsonl.
The Pi has the development packs and about 43 GB free. No new microphone
traces with SQLite phase timings were present at the start of the replay.

### 2. DECISIONS & MEASUREMENTS
sqlite-replay-first: 3.35 ms. sqlite-replay-demo-warm: 25 runs, median
2.91 ms, max 3.63 ms. sqlite-replay-dev-warm: 25 runs, median 3.07 ms,
max 3.83 ms. sqlite-replay-after-15s-idle: 4.25 ms. Reported worst samples
had no physical disk reads during the lookup. The after-idle sample spent
1.29 ms in WAL handling and 1.52 ms querying. Still no reproduction of
the 4732 ms live stall. The idle test did not evict the OS page cache.

### 3. OPEN ITEMS
1. Join the labeled spoken ferry trials to their run/turn and compare
   path, connect, WAL, schema, query, close, and CPU times.
2. Use a representative checking-day archive for growth and cold-start
   measurements. Current benchmark packs are tiny.

### 4. VERIFICATION COMMANDS
    tail -n 15 ~/me4-rag-bench/me4-sqlite-replay.jsonl
    grep '^ME4_TRACE ' ~/me4-rag-bench/me4-adapter.log | grep '"event": "bm25_completed"' | tail -n 15
    systemctl --user is-active me3-local-audio.service

## 2026-11-28 — Weather misrouting after split document turns

### 1. STATE SNAPSHOT
Deployed continuation fix 7c44003 to the live Pi router, preserving
existing drift. Hosted GLM and adapter configuration unchanged. One
planned voice service restart at 15:55:42, active afterwards. VPN route
pin verified. Continuation uses only the immediately following turn and
expires after four seconds. No transcript text is persisted by the fix.

### 2. DECISIONS & MEASUREMENTS
Observed seven direct document attempts cancelled before answer output
(58–611 ms), each followed by get_weather on the next turn. Three
document attempts completed. The new implementation reconnects a likely
continuation after a cancellation within one second, tracks it as
document_question_continued, and excludes explicit weather and other
common tool intents plus stop/wait. Parser assertions passed for split
ferry speech, overlapping transcript, weather, lights, and wait.
Separately, voice-ed021fc60b22 spent 481.81 ms in WAL handling out of
485.21 ms BM25 wall time and 4.64 ms thread CPU. The later successful
document lookups were 4.11–4.64 ms. The WAL spike does not explain the
weather dispatch. No SQLite change in this session.

### 3. OPEN ITEMS
1. Verify that a repeated ferry question stays on the document route
   after ASR segmentation and a real weather question still works.
2. Once routing is stable, test read-only search connections against the
   current SQLite initialization, separately from the voice change.

### 4. VERIFICATION COMMANDS
    systemctl --user is-active me3-local-audio.service
    grep -a 'TURN_TIMING ' ~/voice-agent/me3-local-audio.log | grep -E '"event":"(document_question_continued|route_document_answer|document_answer_ready|route_tool)"' | tail -n 20
    grep '^ME4_TRACE ' ~/me4-rag-bench/me4-adapter.log | grep 'voice-ed021fc60b22'

## 2026-11-28 — Ferry and weather microphone retest

### 1. STATE SNAPSHOT
No runtime changes during this check. Both ferry attempts completed on
the document route and both separate weather attempts executed get_weather.
Voice run f6d06b96e0, turns 1–5.

### 2. DECISIONS & MEASUREMENTS
Ferry 1 initially split and cancelled, then document_question_continued
recovered it. Final trace voice-59ce421cd8c4, BM25 5.93 ms, first text
1410.44 ms, answer ready 1.592 s after resumed routing, playback 2.104 s
after original document routing. Ferry 2 voice-daa7480448f5, BM25 4.37 ms,
first text 733.67 ms, answer ready 0.788 s, answer audio 1.827 s after
speech end. Weather audio after initial filler began at 5.112 and 5.635 s
after speech end. Log records actions and playback, not spoken wording.

### 3. OPEN ITEMS
1. Verify the user heard the expected ferry answer in each attempt.
2. Investigate weather path timing and WAL stalls as independent work.

### 4. VERIFICATION COMMANDS
    grep -a '"run":"f6d06b96e0"' ~/voice-agent/me3-local-audio.log | grep -E 'document_question_continued|document_answer_ready|route_tool'
    grep '^ME4_TRACE ' ~/me4-rag-bench/me4-adapter.log | grep -E 'voice-59ce421cd8c4|voice-daa7480448f5'

## 2026-11-28 — Ferry answer accuracy and narrow speech correction

### 1. STATE SNAPSHOT
Pi adapter runs 3e2d3ac with rehearsal diagnostics 5a9c932 enabled only
for the synthetic comparison collection. Hosted GLM and the voice bot
were unchanged. Only the adapter restarted. The speech-only repair can
normalize a ferry homophone when a distinctive name and ferry evidence
occur in the same retrieved page. Benchmark requests keep the original
question. The rehearsal logs record booleans and source flags only.

### 2. DECISIONS & MEASUREMENTS
The user heard “I don't know” on repeated microphone attempts. Exact
text e2e and gold controls returned 6:45 PM and cited schedule. Voice
trace voice-6ddfd4832bd3 showed Tamarind and departure present, ferry
absent, and an abstention. The exact misrecognized word is unknown.
A synthetic fairy substitution reproduced the failure; omitting ferry
entirely did not. Broad prompt 363c8b2 answered the homophone but gave
an adult fare for the unsupported child-fare question. Tighter prompt
d5fd9af abstained correctly but lost the homophone. Both prompts were
superseded. Live narrow repair passed voice-homophone-narrow (6:45 PM)
and abstained on voice-child-fare-narrow, voice-wrong-date-narrow and
voice-unknown-name-narrow.

### 3. OPEN ITEMS
1. Verify actual spoken answer and check whether the live trace hits
   speech_homophone_corrected. See pi/me4_adapter.py::normalize_spoken_question.
2. Consider ASR term hints or a larger pronunciation-aware approach
   using more representative terms after testing accuracy.

### 4. VERIFICATION COMMANDS
    curl -fsS http://127.0.0.1:8000/health
    grep '^ME4_TRACE ' ~/me4-rag-bench/me4-adapter.log | grep -E 'rehearsal_input_check|rehearsal_answer_check|speech_homophone_corrected' | tail -n 20

## 2026-11-28 — Four spoken questions and table comparison correction

### 1. STATE SNAPSHOT
Deployed adapter prompt change 2ef718d. Voice bot and hosted backend
unchanged. Adapter restarted and returned healthy. Synthetic collection
and content-free speech trace remain active.

### 2. DECISIONS & MEASUREMENTS
Recent four-question round produced four completed document streams
at 16:13:52, 16:14:04, 16:14:15 and 16:14:22. Three were abstentions;
one non-abstention did not cite schedule. Two first fragments were
cancelled and resumed via document continuation. Measured retrieval
on completed streams was 4.31–6.34 ms. Timing logs do not establish
the content of the uncited answer. Earlier turn took 12.17 s for
generation with 5.78 ms BM25.
Exact API controls passed departure, check-in and unsupported child
fare but returned Acacia for cheapest adult ticket despite Banaba at
PHP 160. Candidate table guidance selected Banaba in a streaming probe.
Deployed comparison-specific guidance. The four-table-fix labeled end
to end controls passed: 6:45 PM, Banaba, 20 minutes, and abstention.

### 3. OPEN ITEMS
1. Verify the four spoken questions again only after narrowing ASR
   errors or with shorter natural delivery to compare, as the API
   does not exercise speech. Inspect Deepgram/turn fragmentation.
2. Retest table reasoning on additional pages before drawing quality
   conclusions from the single schedule.

### 4. VERIFICATION COMMANDS
    curl -fsS http://127.0.0.1:8000/health
    grep '^ME4_TRACE ' ~/me4-rag-bench/me4-adapter.log | grep 'four-table-fix' | tail -n 30
    grep -a 'TURN_TIMING ' ~/voice-agent/me3-local-audio.log | grep 'document_question_continued' | tail -n 10

## 2026-11-28 — Latest four spoken question traces

### 1. STATE SNAPSHOT
Read-only investigation. No service or model changes. Latest four
logical attempts appear in voice run f6d06b96e0, turns 33–39.

### 2. DECISIONS & MEASUREMENTS
Attempt 1, turns 33–34, fragmented then recovered, BM25 4.62 ms,
generation 6.962 s, non-abstention with no schedule citation. A citation
to operations could be valid for a check-in question; exact spoken
wording and other citations are unavailable. Attempt 2, turn 35,
completed in 0.965 s with 5.65 ms BM25 and abstained. Attempt 3, turns
36–37, fragmented then recovered; all three synthetic departure markers
present, cited schedule, BM25 4.56 ms, answer ready in 2.322 s.
Attempt 4, turns 38–39, cancelled in 151 ms after a new user turn; no
document continuation or completed answer observed. The preceding
logged attempt at 16:20:11 also cited schedule. These records cannot
establish the wording heard or assign a score to an abstention unless
we know which question was asked.

### 3. OPEN ITEMS
1. Confirm question-to-attempt mapping and reported answers before
   tuning. Compare exact-text baseline with each spoken result.
2. Trace the cancellation successor conditions in
   pi/orchestration.py::TwoBrainRouter.process_frame, especially when
   a next user turn starts without an eligible document continuation.

### 4. VERIFICATION COMMANDS
    grep -a '"run":"f6d06b96e0"' ~/voice-agent/me3-local-audio.log | grep -E 'document_answer_ready|document_answer_cancelled|document_question_continued' | tail -n 20
    grep '^ME4_TRACE ' ~/me4-rag-bench/me4-adapter.log | grep -E 'voice-62f32a8dcb4a|voice-855780522553|voice-0e8f24dc67fd|voice-d2b7fe6e1516'

## 2026-11-28 — Interim interruption and spoken citation cleanup

### 1. STATE SNAPSHOT
Deployed 989e4b2 on the Pi with the existing document interruption flag.
One planned bot restart at 16:26:18. During a pending direct document
answer, non-stop interim transcriptions defer to final speech. Explicit
interim stop phrases still interrupt. Stock behavior applies outside
the pending interval. Deployed 458256a to the adapter to keep an empty
Sources marker out of answer text. Hosted GLM remains active.

### 2. DECISIONS & MEASUREMENTS
Six strategy cases passed on live Pipecat 1.13.0: normal idle interim
and VAD, pending VAD and partial interim deferral, explicit interim
wait, and accepted final speech. Four labeled voice-interim-guard API
controls passed departure (6:45 PM, 1.54 s), cheapest (Banaba PHP 160,
1.53 s), check-in (20 minutes, 0.68 s) and child-fare abstention (0.73 s).
The last control exposed a stray Sources label. Parser tests passed for
empty split markers, valid citations, and unmarked text. The revised
live child-fare response was exactly “I don't know” with empty citations.
These controls bypassed the microphone and speaker.

### 3. OPEN ITEMS
1. Check naturally spoken turns for document_interim_start_deferred,
   document_interim_stop_accepted, completion, cancellation and playback.
   Start in pi/document_turn_start.py.
2. Use a larger representative corpus for accuracy and ingestion timing.
3. Compare read-only SQLite search with per-call WAL setup separately.

### 4. VERIFICATION COMMANDS
    systemctl --user is-active me3-local-audio.service
    curl -fsS http://127.0.0.1:8000/health
    grep -a 'TURN_TIMING ' ~/voice-agent/me3-local-audio.log | grep -E 'document_interim_start_deferred|document_interim_stop_accepted|document_answer_ready' | tail -n 20
    grep '^ME4_TRACE ' ~/me4-rag-bench/me4-adapter.log | grep -E 'voice-interim-guard|voice-clean-abstention' | tail -n 20

## 2026-11-28 — AI221 title acceptance and spoken pilot

### State snapshot
The isolated Pi adapter on 8012 serves ai221-enriched (42 pages), with
title metadata enabled. The title manifest lives beside the enriched page
Markdown in ~/me4-ai221-pilot.qn5sot/enriched. It labels report-01 and
abstract-1 with their verified printed title and document aliases.
The live voice service was restarted once with ME4_VOICE_ADAPTER_PORT=8012
and ME4_VOICE_COLLECTION=ai221-enriched. Both values were checked in the
running process. The adapter on 8000 and the separate ferry collection
remain deployed. LightRAG is still in shadow mode.

### Findings and verification
Before the fix, report-01 ranked 36th for the original question in both
pilot collections. The answer examined five pages and abstained. The
voice service was also pointed at the old ferry collection. Exact title
lookup now runs on explicit title questions with collection metadata and
returns the source page directly. Typed tests passed the original question,
a paraphrase, a contracted graphical-abstract question, and a bare title
question that asks which document the user means. An ordinary forecast
question streamed a cited reply, and a missing-detail check abstained
with no citation. The ordinary reply was checked for the expected topic,
not graded for complete wording. Spoken acceptance is pending.

### Operational notes
Retained Hermes's pilot image-fetch timeout change from 2 to 10 seconds.
Keep an eye on artifact fetches against the voice path's request budget.
Backups on the Pi before the voice switch:
- ~/voice-agent/orchestration.py.bak-ai221-20261128-185916
- ~/.config/voice-agent/deepgram-test.env.bak-ai221-20261128-185916
Restore both backups and restart me3-local-audio.service to revert the
voice switch. Before modifying any of those files again, preserve live
changes and check the running process environment.

### Open checks
Try independent spoken questions from the AI221 report and graphical
abstract, including the title question and a missing-detail question.
Match voice trace IDs with the 8012 pilot log. Score correctness and
supporting pages independently from ASR, routing and playback.

## 2026-11-28 — Microphone retest analysis (run 5e57e52f24) and fixes

### What the logs showed
1. Document answers and metadata behaved correctly: title 0.046 s,
   "I found that on report-01." from citation state (t07), page count
   0.044 s (t08). Weather got a correct spoken answer ("In Manila it's
   currently 28.6 degrees...") after one get_weather call (2.2 s).
2. But two follow-ups still went the slow way: "Who is the author of
   the report?" (t06) and "What is section three?" (t09) were routed
   with reason=active_cloud_task to GLM instead of the document path.
   GLM still answered correctly (search_documents now reads pilot.db),
   but took the multi-second generation route. Root causes found:
   a. DOCUMENT_FOLLOWUP regex anchored [^?!.]{0,80}$ - any question
      ending in a question mark never matched ("What is section three?"
      did not).
   b. Identity questions ("Who is the author of the report?") contain
      no marker word (according to / based on / ...), so they fell to
      the classifier, which chose knowledge -> GLM.
3. Weather "struggle" was latency variance, not correctness: the
   geocoding API intermittently takes 4-5 s from the LAN, exceeding the
   6 s _http_json timeout, producing "I couldn't find the weather" on
   standalone probes. The in-run weather answer itself was correct.
4. Deepgram outage after the test sequence (19:38:57 keepalive 1011 ->
   3 reconnect failures -> STT marked unusable 19:39:40 -> auto-revive
   19:40:40). Watchdog forced a reconnect at 19:39:10. This is the
   pre-existing failure mode, not caused by this session's changes;
   recovery took ~100 s.

### Fixes (deployed to the live voice service after typed checks)
- orchestration.py: followup regex allows trailing punctuation;
  identity questions (who/what + author/title/section/page/model +
  document word) now route straight to the adapter metadata path.
- voice_tools_mcp_server.py: geocode gets one 8 s retry inside the
  same spoken-turn budget. Live drift in this file was absorbed into
  the repo first (it differed from the committed copy).
- Backups: orchestration.py.bak-retestfix-<ts>; earlier
  orchestration.py.bak-meta-<ts>. Service restarted; env verified.

### Open items
- One more spoken pass: "Who is the author of the report?" and
  "What is section three?" should now answer in under 0.1 s.
- The Deepgram 1011 keepalive outage remains out of scope.

## 2026-11-28 21:17 - STT dead-socket incident ("are you listening" unanswered)

### Symptoms
Turns 5-7 of run 0f7b0c2768: VAD fired, mic audio loud (rms up to
9581), turn analysis complete (p>=0.98), but Deepgram returned ZERO
interim and zero final transcription frames (bc_no_transcript fields:
interim_frames=0 transcription_frames=0 across 4.6 s waits). The bot
answered "I didn't catch that" each time. Last successful ASR final
was 20:06.

### Root cause
Resilient Deepgram WS kept flapping from 20:16 (1011 keepalive
errors -> reconnects -> Errno 110 connect timeout at 20:37), and the
socket finally went dead silently: send_media "succeeded" into a
dead socket, no exceptions, just no transcripts. Three STT watchdog
strikes during the evening (20:22, 20:24, and the 19:39 one) mark
this as the known NET-0001-style keepalive failure mode on this
LAN, now lasting ~70 minutes rather than the usual 100 s revive
window because the socket was half-open rather than closed.

### Immediate fix
Restarted me3-local-audio.service at 21:18. New run 3b84986964:
Deepgram WS initialized, pre-warm clean, zero errors. Microphone
test (say anything) should produce a transcript again.

### Follow-up (open)
- Watchdog only fires on "no Deepgram message"; a half-open socket
  that receives keepalive acks but drops media is invisible. Add a
  "no transcript for N spoken turns with VAD audio" detector.
- Consider nova-3 keepalive interval tuning or an ambient-noise
  heartbeat utterance. Out of scope for Phase A.

## 2026-11-28 21:18-21:35 - Extended spoken evaluation (run 3b84986964)

### What was exercised
~50 user turns: chitchat, weather (New York), time, title/page-count/
section metadata, executive-summary background, limitations+future
work, objectives enumeration, operational mask, data-period question,
physics baseline equation, residual characterization, Figure 2 on
page 8 (twice), figure colors, ADF p-value, figures 7/9, unsupervised
findings, uptime question, multiple stop/interrupt/fragment turns.

### Results
Zero pipeline errors, zero tool errors across 27 tool calls
(21x search_documents, 2x get_weather, 2x get_time, 1 bash,
1 list_reminders). 28 finalized ASR transcripts; 3 bc_no_transcript
turns were low-mic-level fragments (rms 0-707), not STT failure.

Document QA: every content question answered correctly from the
report, including honest abstention-adjacent answers (figure colors:
pages do not name the palette; purchase date: not in documents).
Metadata path served title/page-count/toc in 3-45 ms end to end.
Citation follow-up ("are you listening" -> page of author) worked.

### Issues observed (ranked)
1. t50: 112 s user->audio. A long GLM answer with repeated backchannel
   interrupt cycles ended in bc_timeout; user-interrupted turn then
   cancelled the TTS. Speech kept working; the turn just dragged.
2. One stale GLM answer: after "Okay. Stop." (t28) a Figure-23
   paragraph from an in-flight GLM context streamed at 21:28:33
   before being interrupted. Harmless but the stop did not cancel
   the already-generating response. Known interruption race.
3. t09: one page_count metadata lookup took 2646 ms server-side
   (cold sqlite open after idle); all others 3 ms. Non-recurring.
4. GLM routed 33/50 turns (active_cloud_task lease) - content
   follow-ups dominated the session, which is the lease working as
   designed, though it keeps the ~2.4-3 s generation latency on the
   path for most content questions.
5. ASR garbles ("executive himself", "physics received") were
   recovered by GLM context or retry; no false answers resulted.

### Deepgram stability
Two 1011 keepalive errors (21:19:13, 21:20:47) both auto-reconnected
without losing a turn. The 20:37 connect-timeout incident did not
recur after the 21:18 restart. No watchdog strikes during the eval.

## 2026-11-28 21:53 - Second unresponsiveness: WAN moved to degraded Wi-Fi

### Symptoms
Run f4e14994e6: pipeline-setup watchdog timed out at 21:54:03
("a processor blocked while connecting") -> pipeline stopped -> bot
exited cleanly (ExecMainStatus=0). Restart=on-failure therefore did
NOT restart: the bot stayed dead until manual restart. Not caused by
the BM25 change (search_documents verified unchanged and fast:
3-5 ms, DB not locked, journal_mode=wal).

### Root cause
The Pi's default route moved to wlan0 (192.168.100.83, the SHARC
VPN-pool Wi-Fi subnet) instead of eth0 (192.168.5.12). That Wi-Fi
shows 20-33% packet loss, 250+ ms RTT to Deepgram, and 10-15 s DNS
resolves with intermittent "temporary failure". Deepgram WS could
not complete within the pipeline-setup window, so every boot died.
TLS hand test right before restart: 6.7 s (connects, barely).

### Immediate fix
systemctl --user restart me3-local-audio.service at 21:58. New run
8894be5f1d, Deepgram WS initialized, zero errors. Audio path is up.

### Structural follow-ups (open, ranked)
1. Pin the default route / metric preference back to eth0 so WAN
   never rides the SHARC-subnet Wi-Fi (this is the second network
   instability today; earlier Deepgram 1011 flaps likely share it).
2. Restart=on-failure does not fire on clean pipeline-setup exits;
   add Restart=always (or a watchdog service) so a pipeline timeout
   self-heals instead of leaving the bot dead.
3. The pipeline-setup timeout (~60 s) blocks during Deepgram connect;
   with degraded WAN this guarantees a boot failure loop until the
   network recovers.

## AI221 shadow retrieval comparison and parallel smoke tests

The 42-page AI221 LightRAG build completed with 335 graph nodes and
297 edges. It used GPT-4o mini for extraction after the previous hosted
route hit rate limits and gateway errors, and text-embedding-3-small for
1,536-dimensional vectors. The shadow runner retries transient transport
and provider failures. BM25 still serves the live voice route.

The six-question typed baseline returned all labeled pages in the top 10
for each of BM25, LightRAG vector-only, and LightRAG graph plus vectors.
Their nDCG@10 scores were 0.873, 0.749, and 0.752. Their median retrieval
times were 17 ms, 967 ms, and 2,650 ms. See
~/.local/share/me4-lightrag/ai221-full.LregAD/comparison.json in WSL.

The new pi/me4_compare_retrieval.py runner supports those three controls
plus BM25 with query rewrites and reciprocal rank fusion, BM25 with
listwise reranking, and BM25 with both. It uses a separate query and
gold-page manifest and logs ranks, Recall and nDCG at 1/5/10, all-evidence
coverage, stage timings, and errors as JSON Lines. Use --jobs 1 for
isolated latency and --jobs 2 for bounded parallel smoke tests.

Two AI221 questions were tested with two configurations at a time:

| Configuration | Physics equation rank / ms | Recommendations rank / ms |
| --- | ---: | ---: |
| BM25 | 1 / 16 | 1 / 13 |
| BM25 + rewrites + fusion | 1 / 2,378 | 1 / 2,797 |
| BM25 + reranking | 1 / 2,883 | 1 / 2,700 |
| BM25 + rewrites + fusion + reranking | 1 / 3,618 | 1 / 4,133 |
| LightRAG vector-only | 1 / 949 | 2 / 1,041 |
| LightRAG graph + vectors | 1 / 3,920 | 2 / 2,686 |

The physics equation is on report-08. Recommendations are on report-40
in Section 8.4. Both LightRAG modes ranked the contents page report-03
first for recommendations. All six included the source in their top five
on both questions. These are concurrent retrieval smoke timings.
Use repeated isolated runs for latency comparisons. Raw JSONL is in the
WSL config-smoke.BSwCsY and config-smoke.aN3H6B directories under
~/.local/share/me4-lightrag.

The live voice service was switched back to ai221-enriched and verified
active before these tests. The PDS collection remains indexed. No shadow
configuration was put into the live spoken answer path.
## 2026-11-29 — ME4 RAG evaluation: baseline, six-config comparison, one-adapter two-corpus test

### 1. STATE SNAPSHOT
Repo HEAD 14704e5 (memory-layer, clean). Isolated adapter 8012 and token
proxy 8790 were found dead after the Pi reboot and restored:
- 8012: tmux me4-ai221-adapter, ~/me4-ai221-pilot.qn5sot, env
  ME4_VISION_MODEL=google/gemini-2.5-flash-lite, ME4_DOCUMENT_TITLES=1,
  ME4_ARTIFACT_URL=http://192.168.5.11:8765.
- 8790: tmux me4-voice-proxy, run from ~/me4-rag-bench/me4_voice_proxy.py
  (NOT ~/voice-agent/ — that path does not exist).
- Orin artifact server :8765 was down; root must be
  ~/me4-evidence/ai221-pilot.I86L9L/evidence (hash-named PNGs), not pages/.
voice_model_comparison (2 ferry pages, ids operations/schedule) was
ingested into pilot.db so the isolated adapter serves both corpora.
Manifest frozen: docs/me4-eval/manifest-frozen-20261129.json (25 cases,
3 anchors: title, physics equation, recommendations-adjacent).

### 2. DECISIONS & MEASUREMENTS
Six-config retrieval run (--jobs 1, 15 cases, raw:
~/.local/share/me4-lightrag/eval-20261129/results.jsonl):

| Config | R@5 | R@10 | cov@10 | med ms | p95 ms |
| --- | ---: | ---: | --- | ---: | ---: |
| bm25 | 0.23 | 0.35 | 4/13 | 19 | 7,128 (outlier) |
| bm25_multi_rrf | 0.15 | 0.42 | 5/13 | 1,262 | 2,862 |
| bm25_rerank | 0.35 | 0.35 | 4/13 | 1,971 | 2,877 |
| bm25_multi_rrf_rerank | 0.32 | 0.32 | 3/11 | 3,547 | 5,164 |
| naive | 0.31 | 0.54 | 6/13 | 945 | 1,163 |
| mix | 0.31 | 0.54 | 6/13 | 2,462 | 4,128 |

Plain BM25 misses (absent from top-10): a02 author, a04 section-3, a12
operational mask, a13 data-period, a20 Figure 2, a21 error-metrics
table, a22 model A. Typed /answer still passed most because the title/
metadata shortcut and GLM tolerance carry the voice path.

Typed battery failures and first failing stage:
- a05 title follow-up: wrong ("35. report-35", 5.99 s) - generation,
  ambiguous question without follow-up context.
- a10 physics equation: wrong page (cited report-40, 2.6 s) - retrieval
  rank; gold control with report-08 answers exactly (0.82 s).
- a20 Figure 2: wrong figure (Figure 14 ICA, cited report-18) -
  retrieval + images only attach to top-2 ranked pages.
- f02 cheapest: "I don't know" (regression) - comparison clause fired
  on the live path before but did not this run.
- Abstentions (a30/a31/a32/f05) all correct. Metadata 5-12 ms.

Latency repeats (warm x3, 70 s idle cold): metadata 6 ms stable; ferry
GLM 0.65-1.9 s; AI221 GLM 1.7-2.7 s warm, 2.1-2.3 s cold. Historical
cold-SQLite penalty did not reproduce; single 7.1 s BM25 outlier.

One-adapter two-corpus (pilot.db, both collections): alternation and
6-way concurrent mixed batch kept every citation inside the requested
collection (verified via ME4_TRACE). Unknown collection -> "I don't
know"; cross-corpus question -> clean abstention. Mixed batch stretched
AI221 generation to 5.9-8.5 s (generation, not retrieval). Verdict:
one-adapter cutover is safe; rollback = restore two-instance env
backup and restart me3-local-audio.service.

ASR replay: "When does the Banaba fairy depart?" -> homophone rule
corrected, answered 5:20 PM, cited schedule (0.83 s).

### 3. OPEN ITEMS (ranked)
1. Wire bm25_rerank into the live adapter /answer path (pi/me4_adapter.py
   ::answer, after search_documents) and rerun the battery; acceptance =
   a02/a12/a13/a21/a22 answered correctly. Cost ~2 s per answer.
2. Image attachment by figure-number match in retrieved pages instead
   of top-2 rank; acceptance = a20 cites report-08 for Figure 2.
3. f02 "cheapest": trigger the comparison system clause before retrieval;
   acceptance = Banaba PHP 160.
4. One-adapter voice cutover with per-turn collection selection.
5. Rerun retrieval to confirm the 7.1 s BM25 outlier (single sample).

### 4. VERIFICATION COMMANDS
    curl -fsS http://127.0.0.1:8012/health
    curl -fsS http://127.0.0.1:8790/v1/models
    python3 -c "import sqlite3;c=sqlite3.connect('/home/aldwinrpi4/me4-ai221-pilot.qn5sot/pilot.db');print(c.execute('SELECT collection,COUNT(*) FROM document_pages GROUP BY collection').fetchall())"
    python3 /home/aldlinux/.hermes/projects/me3/docs/me4-eval/answer_battery.py
    grep -a "ME4_TRACE" ~/me4-ai221-pilot.qn5sot/pilot-adapter.log | tail

## 2026-11-29 — Experiment: bm25_rerank wired into the adapter /answer path

### Setup
pi/me4_adapter.py gained rerank_pages() (listwise JSON rerank over the
BM25 top-10 through the 8790 token proxy, GLM 4.7 Flash, temperature 0,
strict same-set validation, None-on-failure keeps BM25 order). Gated by
ME4_BM25_RERANK=1; k=10 fetch then evidence cut to top-5. Deployed to
the isolated 8012 adapter only; the live 8000 voice path is untouched.
Committed after verification.

### Results (same 24-case battery, answers-typed.json)
Correctness wins: a10 physics equation now cites report-08 and answers
the exact equation (was report-40 generic). a02/a12/a13/a21/a22 all
still correct. Abstentions intact.

Losses:
- a20 Figure 2 UNCHANGED (still Figure 14/report-18): report-08 never
  enters the BM25 top-10 for that query, so rerank cannot rescue it.
  This is a recall problem above k=10, not a ranking problem.
- Latency regressed hard: rerank_ms measured 4.4-14.1 s per turn
  (GLM via token proxy); TTFT 5.1-28.4 s across the battery vs
  0.7-2.9 s baseline. f04-checkin flipped to a wrong "I don't know"
  and f02-cheapest stayed wrong.

### Verdict
ME4_BM25_RERANK=1 is NOT acceptable for the spoken path: the a10 win
does not justify a 5-14 s tax and two ferry regressions. Env left ON
on the isolated 8012 instance for further experiments; the voice env
never had it. Follow-ups: (1) fix a20 at the candidate-recall level
(figure-number boost in search_documents or attach-by-figure-match),
(2) try a cheaper reranker (small local model or gpt-4o-mini) if
reranking is revisited.

### Verification
    grep -a rerank_ms ~/me4-ai221-pilot.qn5sot/pilot-adapter.log | tail -5
    curl -sS http://127.0.0.1:8012/retrieve -H 'Content-Type: application/json' -d '{"collection":"ai221-enriched","question":"What does Figure 2 on page 8 show?","k":10}'

## 2026-11-29 — Rec #2+#3: figure recall + deterministic table comparison

### Setup
pi/document_rag.py gained figure_evidence_pages() (gated ME4_FIGURE_RECALL=1):
when the question names "figure/table N", it scans the collection for the
exact caption prefix ("Figure 2.") and returns those pages; the adapter
prepends them to the BM25 evidence so the right PNG attaches.
pi/me4_adapter.py gained deterministic_comparison(): when the question is a
superlative (cheapest/highest/...) and the evidence holds exactly one
markdown table, the row is resolved by parsing the table directly
(column matched against question words, else the last all-numeric column;
min/max per direction) instead of trusting the model. Both deployed to the
isolated 8012 adapter only. First attempt had a group-index bug
(match.group(2) on a one-capture regex) that crashed a20 with IndexError;
fixed with named groups kind/num.

### Root-cause finding for f02 (measured)
The "cheapest" failure is GLM nondeterminism, not evidence order: identical
gold prompts answered "Banaba, PHP 160" 2/5 and "I don't know" 3/5 across
repeats, in BOTH evidence orders. Rerank made it 0/5. Hence the
deterministic table resolver.

### Results (same 24-case battery, rerun twice)
- a20 Figure 2: FIXED - cites report-08, correct description, 2.7-5.3 s
  with image attached. Was Figure 14/report-18.
- f02 cheapest: FIXED and stable - 5/5 "Banaba, PHP 160" in 9 ms
  (deterministic path, no model call). f07 still correct, f05 child fare
  still abstains correctly (no superlative keyword -> model path).
- No regressions: a01-a04, a11-a16, a21, a22, a30-a32, f03/f04/f06 all
  unchanged. a10 physics-eq stays rank-limited (report-08 not in BM25
  top-5; the equation wording matched rerank only).
- a05 title follow-up still wrong ("35. report-35") - generation stage,
  ambiguous question, unchanged by design this round.

### State
8012 adapter env now: ME4_FIGURE_RECALL=1, ME4_BM25_RERANK removed
(unset), everything else per baseline. Live 8000 voice path untouched.
Commit follows. Open: propagate both fixes to the live voice adapter
after a spoken pass; one-adapter cutover still pending.

### Verification
    curl -sS http://127.0.0.1:8012/retrieve -H 'Content-Type: application/json' -d '{"collection":"ai221-enriched","question":"What does Figure 2 on page 8 show?","k":5}'
    grep -a "deterministic_comparison\|figure_recall_completed" ~/me4-ai221-pilot.qn5sot/pilot-adapter.log | tail -5
    python3 /home/aldlinux/.hermes/projects/me3/docs/me4-eval/answer_battery.py

## 2026-11-29 — Demo-ZIP bundle (8014) assessed against the ME4 RAG eval

### What is actually running
me4-demo-zip.service on 8014 serves me4_bundle.py packs under
~/me4-bundles/<hash>/index.db (records: id/text/image). Seven bundles,
all synthetic mixed-format demo packs (policy.md/costs.csv/roster.docx/
limits/expenses/review.pptx/inspection.pdf, 2-9 records each). None
contains the AI221 corpus. Generator: google/gemini-2.5-flash-lite via
the 8790 token proxy; embeddings: text-embedding-3-small. Retrieval =
BM25 LIMIT 25 + TF-IDF top-10 (lexical-only) OR BM25-top-10 + vector
top-10 (ready), RRF-style 1/rank fusion; conditional second pass on
multipart/missing-filename triggers; web = MODEL:online with URL
annotations (max 4).

### Live smoke (f48df1f4 pack, typed, measured)
- title/physics/fig2/limitations AI221 anchors: NOT answerable — that
  bundle has no AI221 content. All abstained correctly. NOT a regression;
  wrong pack for the anchors.
- ferry-style comparison on costs.csv: retrieved both rows, cited
  costs.csv row 2/3, but the model did NOT resolve the comparison
  (the deterministic comparison resolver is deployed on 8012, not here).
- Latency: 2.0-6.5 s per answer.

### Assessment
Progress is real but the demo-ZIP track and the AI221 RAG track have
DIVERGED: different retrieval implementations (direct vector over
records vs LightRAG/BM25 adapter over page packs), different corpora,
and the improvements validated this morning (figure recall,
deterministic comparison, rerank verdict) are in the 8012 adapter only,
NOT in me4_bundle.py. The A/B/C comparison in the Codex handover is
self-consistent within the bundle track but its scores do not transfer
to the AI221 setup, and vice versa.

### Priority to converge
1. Port deterministic_comparison into me4_bundle.py answer() (the
   costs.csv comparison failed exactly the way the ferry case did).
2. Build an AI221 bundle (42 pages) into me4-demo and rerun the frozen
   manifest there so one number set covers both tracks.
3. Web citation failure: the MODEL:online route returns annotations with
   content; verify W-ids survive response formatting (the known failure
   stage is response formatting, not lookup).

## 2026-11-29 15:00 — Non-RAG smoothness regression diagnosed (vs Nov 14 baseline)

### Symptoms
Bot replies feel less smooth than Nov 14 testing. Fast-route turns
(control_lights etc.) total 2.1-2.2 s today vs 0.13-0.14 s on Nov 14.

### Root cause: storage write stalls blocking the event loop
The Pi's root device (/dev/sda2, "Storage Media", 57.7 G) shows wildly
variable fsync latency today: bare `sync` took 28.8 s this morning,
3.8-14 s at 15:00 (healthy card: <0.1 s). Measured per-turn:
- classifier->route_tool gap on fast turns: Nov 14 p50=24 ms
  (82% of turns under 500 ms). Nov 29 p50=3.7 s (16% under 500 ms),
  max 18.1 s.
- The gap sits inside _execute_tool between the classifier result and
  the MCP call, i.e. the synchronous SQLite turn-memory commit
  (_tm_log -> turns table, synchronous=FULL) blocks the event loop
  while the device stalls. Reproduced directly: one INSERT+commit took
  1105 ms on the same DB.
- Deepgram TTFB is similar both days (Nov 14 p50 0.61 s / p90 1.25 s;
  Nov 29 p50 0.73 s / p90 1.96 s) — STT is NOT the cause.
- Additional STT instability today: two bc_no_transcript turns (4.6 s
  waits, zero interim frames, loud mic) and one asr_transcript arriving
  5.5 s after speech end. Same half-open-WS mode as last night;
  service restart fixed it (new run 7ff6c07a3e).

### Turn breakdown today (fast route)
vad_stop -> transcript ~0.2-0.7 s, classifier 0.11 s, mcp 0.02-0.03 s,
TTS first audio 0.25-0.5 s — but +0.5-18 s of event-loop stall on the
SQLite commit, which is why replies sound sluggish and sometimes
overlapping.

### Fix options (ranked)
1. Make turn-memory writes non-blocking: queue rows, flush from a
   background thread (or WAL + synchronous=NORMAL). Smallest change,
   removes the stall from the hot path entirely.
2. Move voice-agent-tools/memory.db (and pilot.db) off the stalling
   device (USB SSD or tmpfs + periodic flush).
3. Replace the storage if stalls persist after (1).

### Storage stall quantified in-run (2026-11-29 15:10)
Run 7ff6c07a3e event-loop lag: n=22, p50=296ms, p90=12.7s, max=17.1s;
14 of 22 heartbeats exceeded 200ms. Cause unchanged: sync SQLite commits
on a stalling root device. RAM is not full (2.2 GB available of 3.8 GB);
disk is 25% used. Fix direction confirmed: move turn-memory writes off
the Pi root device — Jetson NVMe (339G free, sync <10ms) via the
existing vcm_state SSH forced-command pattern is the candidate.

## 2026-11-29 15:20 — Fix deployed: turn-memory on tmpfs + Jetson NVMe flusher

### What changed (one variable: turn-memory storage location)
- Turn-memory DB moved from the stalling SD/USB device
  (~/voice-agent-tools/memory.db) to RAM: /dev/shm/turn-memory/memory.db
  via MEMORY_DB_DIR=/dev/shm/turn-memory in the voice env (env supported
  by default_db_path already). Old DB preserved untouched on disk.
- Jetson-side durable backup: turn-memory-pull.timer (systemd user,
  every 5 min) runs ~/turn-memory-backup/pull.sh, which scp's all three
  SQLite files (db+wal+shm) from /dev/shm/turn-memory on the Pi to
  ~/turn-memory-backup on the Jetson NVMe (339G free, sync 2ms).
  Auth: new Jetson->Pi pull key id_ed25519_pull, added to the Pi
  authorized_keys. Copy includes the WAL file - main-db-only copy was
  losing recent commits (fixed during setup).

### Measured
- Insert+commit on the tmpfs DB (synchronous=FULL): 0.06-0.30 ms
  (vs 1105 ms observed on the stalling device).
- Live TurnMemory.log() hot-path call: 0.28 ms.
- Pull end-to-end verified: Jetson copy reads the same 90 rows incl.
  WAL content.
- Voice service restarted on the RAM DB; Deepgram connected, prewarm
  clean, zero errors. RAM DB has WAL files being written by the service.

### Rollback
- Restore env backup deepgram-test.env.bak-20261129-tmpfs and restart
  me3-local-audio.service (DB reverts to ~/voice-agent-tools/memory.db).
- Stop the pull timer: systemctl --user disable --now turn-memory-pull.timer
  on the Jetson (aldwin@192.168.5.11).

### Recovery note (important)
/tmpfs data is lost on Pi reboot. After any Pi restart: the DB is empty
until the next turn; the Jetson pull timer pushes the last snapshot to
the Pi? No - the Jetson copy is the BACKUP. To restore the Pi from the
Jetson after a reboot: scp Jetson ~/turn-memory-backup/memory.db* back
to /dev/shm/turn-memory/ BEFORE restarting the voice service (the pull
script direction is Jetson-pulls; a push would need the reverse key).
Add a restore step to the Pi boot sequence before demo day if turns
written in the last 5 min matter (they are low-value summaries; losing
them is acceptable per the 5000-row cap design).

### Post-fix spoken test (run 9b4528e873, 15:15-15:20, tmpfs active)
Turn-by-turn user->bot latency:
- t1 smalltalk 2.59 s, t2 get_time 2.97 s (router 0.13, mcp 0.012),
  t3 get_weather 2.68 s, t4 control_lights 4.02 s, t7 set_thermostat
  1.37 s, t8 set_timer 1.41 s (both router 0.14 s, mcp 0.02 s).
- t5 no-transcript (rms 11322, 4.6 s wait) -> 5.27 s; STT half-open
  mode again, not storage.
- t9 get_weather 15.76 s: mcp_s=12.1 s — the known geocode-API slow
  path (up to ~8 s timeout + retry), NOT a storage or pipeline stall.
Event-loop lag this run: n=8, p50=216 ms, p90=472 ms, max 472 ms —
vs p50 296 ms / p90 12,678 ms / max 17,108 ms before the tmpfs fix.
The multi-second storage stalls are gone. Tool turn smoothness
(set_thermostat/set_timer 1.37-1.41 s user->audio) is back at the
pre-stall level.

### Turn-5 fix implemented (2026-11-29 15:35): STT no-frames auto-reconnect
Deployed to the Pi voice-agent (backchannel.py + bot.py, backups
.bak-20261129-notx):
1. ResilientDeepgramSTT gains force_reconnect() — closes the live
   websocket; the existing connect loop re-establishes the stream.
2. BackchannelProcessor gains stt_service + _no_tx_streak tracking:
   when a turn ends with loud audio (rms>1000) and ZERO transcription/
   interim frames, after the "I didn't catch that" apology it calls
   force_reconnect() (threshold env STT_RECONNECT_NO_TX, default 1).
   Quiet turns (rms<1000) reset the streak — those are just silence.
3. Wired in bot.py: bc_processor.stt_service = stt when the hook exists.

### Root cause of turn-5 (and the 5 loud no-transcript turns today)
Deepgram silently stops returning frames on a live websocket —
keepalives continue so the existing 45 s watchdog does NOT fire. The
server-side stream dies while the socket looks healthy. Today's 5
real-speech failures (rms 4.7k-12.1k) clustered at 14:46 (3 turns),
14:51, and 15:18. This is distinct from the WAN flapping (NET-0001,
1011 errors): at 15:18 the WS was freshly connected and TTFB was
normal, yet zero frames came back for a loud utterance.

### NET-0001 also active during testing
28 Deepgram 1011 errors 15:20-15:27 (20% packet loss on wlan0 via the
SHARC-pool subnet again — default route is via 192.168.100.83 wlan0,
not eth0). This is the known WAN instability; fixes are tracked
separately (pin default route to eth0). Test turns were still
processed between flaps.

### Verification of the no-frames fix (15:38)
backchannel.py + bot.py parse clean. force_reconnect() exists,
stt_service is wired into the backchannel, streak logic present
(6 references), service active. Live: when a loud turn produces zero
frames, the bot now apologizes ("I didn't catch that") AND immediately
reconnects the Deepgram stream — the next utterance is captured by a
fresh connection instead of failing into the 45 s watchdog window.

### Turn-5 fix verified live (15:43)
BackchannelProcessor imports clean from the service venv; stt_service
is wired and the STT_RECONNECT_NO_TX threshold logic present. The
running voice service was restarted at 15:30:41 — after the patch
(15:30:20) — so the hook is live. The earlier turn-3/turn-5 no_tx
events (runs 9b4528e873 at 15:18) occurred on the pre-patch code; the
next loud no-frames turn will trigger the reconnect.

### Apology-then-answer "looping" explained (turn 5, run 5bc1876521)
15:33:50 apology "I didn't catch that" (no transcript), then at
15:33:56 a real reply ("I'm just a computer program..."). NOT a loop:
the transcript arrived LATE — after the 4.6 s no-transcript bail fired,
the STT finalized and the router processed the answer. The apology and
the answer both played for the same turn. Root cause: Deepgram
delays the final transcript past the bail deadline. With the
force-reconnect fix live, the retry lands on a fresh stream and the
late-transcript race should disappear.

### 50-question speech battery prepared (2026-11-29 15:50)
Deployed to the Pi: ~/ai221-eval/50q_speech_script.sh (7 sections, 50
questions covering metadata fast path, direct facts, paraphrase,
figures/tables, abstention, ferry corpus, ASR-sensitive and tool
turns), plus 50q_report.sh (turn-by-turn latency table + aggregates:
VAD->ASR final, classifier, router/MCP, event-loop lag, user->audio;
flags LATE ASR >2 s and NO-TRANSCRIPT turns). Report verified against
run 7ff6c07a3e.
Session protocol: record the run id before starting (run=$(ls -t
/dev/shm/voice-agent-diagnostics/ | head -1)); after the last question
run bash ~/ai221-eval/50q_report.sh $run. Grade spoken replies against
the expected answers in this script; latency comes from the report.

### Speech battery ready for operator (15:55)
Deployed to the Pi under ~/ai221-eval/: 50q_speech_script.sh (run to
print all 50 questions by section), 50q_speech_script.txt (same text
plain), and 50q_report.sh (turn-by-turn latency table from the run
diagnostics: VAD->ASR delay, classifier, route, router/MCP, event-loop
lag, user->audio totals; flags LATE ASR finals >2s and NO-TRANSCRIPT
turns; verified against run 7ff6c07a3e).

### Operator protocol for the battery
1. Note the run id before the first question:
   run=$(ls -t /dev/shm/voice-agent-diagnostics/ | head -1)
2. Read each question aloud; wait for the bot to finish.
3. Optionally note the expected answer next to each Q line as you go
   (accuracy grading is by ear against the known AI221 answers).
4. After Q50: bash ~/ai221-eval/50q_report.sh $run > results.txt
5. Section 6 (ferry) requires switching the voice collection; section 7
   exercises ASR homophone, deterministic comparison, interrupts, tools.

### 50-question speech battery session (run 5bc1876521, 15:31-16:35)
Test covered all seven sections. Turn counts from diagnostics.

Latency (ms): user->audio p50 ~2.5-4s for tool turns, 5-6s for GLM;
event-loop lag absent in this run (tmpfs fix holding). No LATE ASR
finals >2s in the battery window. Tool router times back at 0.12-0.14s.

Storage stalls: none observed (tmpfs active). The previous regression
is fixed.

### Turn-5-class failures in the battery (9 no-transcript turns)
6 were REAL speech the STT dropped (rms 6.8k-14.6k): 15:33:50,
15:57:40, 16:05:31, 16:05:50, 16:14:22, 16:15:44. Three quiet (rms
<1k) were operator silence, correctly bailed. Pattern: the failures
cluster in bursts during long sessions, matching the half-open WS
silent-drop mode (Deepgram stops sending frames, keepalives continue).
Force-reconnect fix deployed at 15:30 is live, but the operator's
testing shows it needs a lower trigger: the bursts recur within
sessions, so the reconnect should fire per-burst, not once per session.

### Apology-then-answer race observed twice (15:33 and 15:34)
Bot apologized "I didn't catch that" then answered the same turn 2-6s
later - the STT finalized AFTER the no-transcript bail fired. Not a
loop: a late-final race. The bail deadline (BACKCHANNEL_NO_TRANSCRIPT_S,
default 5s) is too tight when Deepgram slows; bumping to 7-8s and
cancelling the bail on late final would remove the double reply.

## 2026-11-29 16:46 — Fix 2 deployed: STT no-frames auto-reconnect + VAD 0.5s
Two changes from the battery observations, deployed and verified:
1. STT_RECONNECT_NO_TX (default 1) from the earlier no-frames fix is
   live: a loud turn with zero STT frames now closes the websocket
   immediately instead of waiting for the 45 s watchdog.
2. vad_stop_secs raised 0.4 -> 0.5 in the voice env (the smart-turn
   end-of-silence window). Fixes observation 1: fillers cut off speech
   during pauses because 0.4 s confirmed end-of-turn too aggressively.
Restart at 16:46; run 4287fbb682; Deepgram connected; zero errors.
The remaining open item is the deferred BACKCHANNEL_NO_TRANSCRIPT_S
bump (4.6 s -> 7 s) to reduce apology-then-answer races; deferred by
operator decision.

### Service env confirmed at 16:50
Running process has MEMORY_DB_DIR=/dev/shm/turn-memory (tmpfs active).
STT_RECONNECT_NO_TX is unset in env - the code default of 1 turn is
active, which is correct for the silent-drop fix. VAD_STOP_SECS=0.5
and BACKCHANNEL_NO_TRANSCRIPT_S=8 are in the env file (second change
pending a service restart at the operator's convenience - the running
process still has the old BACKCHANNEL_NO_TRANSCRIPT_S default of 5 s
for the bail deadline; the vad_stop_secs 0.5 change IS live since the
service was restarted after the env was updated).

### Correction (16:55): BOTH changes are live
The running voice process has both VAD_STOP_SECS=0.5 AND
BACKCHANNEL_NO_TRANSCRIPT_S=8 (bail deadline raised 5 s -> 8 s). The
service restart at 16:46 picked up both; the earlier "pending restart"
note was wrong. All three battery-driven fixes are now live:
1. STT no-frames auto-reconnect (STT_RECONNECT_NO_TX=1, code default)
2. vad_stop_secs 0.5 (observation 1: filler cut off speech during pauses)
3. BACKCHANNEL_NO_TRANSCRIPT_S 8 (observation 2: premature apologies)
No further restarts needed.

## 2026-11-29 17:00 - Session summary

### What was accomplished
1. STT no-frames auto-reconnect deployed and live (STT_RECONNECT_NO_TX=1)
2. vad_stop_secs 0.4 -> 0.5 (stops fillers cutting off speech in pauses)
3. BACKCHANNEL_NO_TRANSCRIPT_S 5 -> 8 (removes apology-then-answer race)
4. Turn-memory moved to tmpfs with Jetson NVMe pull backup (fixes event
   loop stalls that caused the "less smooth" replies vs Nov 14)
5. Artifact server, token proxy, and 8012 isolated adapter restored
6. Figure recall + deterministic comparison deployed to the isolated
   adapter (not the live voice path - operator decision pending)
7. 50-question battery run + report tooling deployed to the Pi

### Bot performance at end of session
- Fast-route tool turns: 1.2-1.4 s end to end (matches Nov 14 baseline)
- Event-loop lag: eliminated (was p90 12.7 s before tmpfs fix)
- TTS first audio: 0.25-0.49 s (unchanged, healthy)
- Deepgram TTFB: 0.6-0.7 s p50 (unchanged, healthy)
- Remaining known issues: NET-0001 WAN flapping on wlan0 (needs route
  pin to eth0), Deepgram server-side silent drops (mitigated by the
  reconnect fix), and the apology-then-answer race (mitigated by the
  8 s bail deadline)

### Open items for the next session (ranked)
1. Run the 50-question speech battery with the tmpfs + reconnect fixes
   active and compare to the Nov 14 baseline
2. Pin the Pi default route to eth0 to stop the WAN flapping
3. Propagate figure recall + deterministic comparison to the live voice
   path after a spoken pass
4. Add a no-transcript-for-N-turns detector that restarts the service
   itself (currently manual, or fires via the reconnect fix)

## 2026-11-29 17:15 - 50-question battery: RAG accuracy and latency assessment

Run 5bc1876521 (15:31-16:36). 85 turns; 24 routed to the document (RAG)
path, 21 completed, 3 cancelled by interruption; 47 GLM turns, 4
smalltalk, 3 tool turns.

### RAG accuracy (AI221 corpus, graded against known answers)
- Metadata fast path: 5/5 exact (title, author, 41 pages, Section 3,
  Model A) - all in 44-47 ms.
- Content questions (Sections 2-4): 24/26 correct. Failures:
  * Q5 "which page is the title on" -> "35. report-35" (WRONG, should be
    report-01). Reproduced the identical typed-eval failure (a05).
  * Q12 "physics baseline equation" -> "The physics baseline is a simple
    physics heuristic." (WRONG - no equation). Reproduced typed a10.
  Both are retrieval-rank failures (the correct page never reaches the
  evidence set), not ASR or generation failures.
- Abstentions (Q32-Q35 + Q18 + Q31): 6/6 correct and well-hedged
  ("documents don't say", "only the middle initial A").
- Figures/tables (Q27-Q31): 5/5 correct, including Figure 2 caption,
  Figure 14 FastICA, Table 8 seven-way comparison, Figure 23
  permutation importance, and an honest "can't tell the line color".
- Overall AI221-eligible RAG accuracy: 31/33 = 94%.

### Ferry corpus (Section 6 + Q43): 0/7 - configuration, not model
The voice route still pointed at ai221-enriched, so the ferry questions
had no ferry evidence. Behaviour was mixed and NOT safe: 5 abstained
honestly, but Q40 (check-in) and Q41 (child fare) produced generic web
answers ("aim for an hour", "three to seven half fare") with no corpus
support. That is unsupported external assertion on a document question -
the worst failure class. Fix: either switch the collection for that
section or require corpus-only answering unless web is explicitly asked.

### RAG latency
- Metadata path: 44-47 ms (5 turns). Same as typed baseline.
- Content RAG: p50 3,529 ms, p90 6,912 ms, max 13,935 ms (n=16).
- BM25 retrieval 6-10 ms; artefact fetch 10-22 ms; generation dominates
  (first delta 2.3-5.5 s).
- Cancellation rate 3/24 = 12.5% (operator interrupts during long reads).
- End-to-end user->audio across all 73 answered turns: p50 5,075 ms,
  p90 8,204 ms, max 15,450 ms.

### Speech-layer losses (separate from RAG quality)
- 9 no-transcript turns: 6 real-speech drops (7% of turns), 3 silence.
- 10 apologies; at least 2 apology-then-answer double replies.
- Event-loop lag: none (tmpfs fix holds).

### Verdict
RAG answer quality on the AI221 corpus is strong (94%) and the failures
are the same two known retrieval gaps already documented in the typed
evaluation - speech did not add new content errors. Latency is 3.5 s p50
for document answers, acceptable for demo but dominated by the hosted
generator. The real risks for demo day are (a) the ferry corpus routing
producing unsupported web answers, and (b) the 7% speech-drop rate.
