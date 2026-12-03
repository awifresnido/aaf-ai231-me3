# Voice dashboard

The dashboard on port 9010 runs on the Pi and is reached over the existing SSH tunnel. The dashboard backend and the local Pipecat worker run as the same user.

Build the frontend from this branch with `npm ci` and `npm run build` in `dashboard/frontend`. Deploy the backend and `frontend/dist` into the dashboard service's working directory. For the Pi worker, copy `pi/dashboard_dialogue.py` alongside the deployed `bot.py` and apply `pi/bot-dialogue.patch` from the bot directory with `patch -p1`. Restart the dashboard and local audio services to load the integration.

The backend uses `DASHBOARD_JOBS_URL` for the report-job service (default `http://127.0.0.1:8017`) and `DASHBOARD_ASR_URL` for Whisper (default `http://192.168.5.11:8090/inference`). Both services share the default socket path `/run/user/<uid>/me3-dashboard-voice.sock`, which can be overridden with `DASHBOARD_VOICE_SOCKET` on both. Browser audio requires WebM recording support and FFmpeg on the Pi.

Apply `pi/speak-mic-gates.patch` in the Pi bot directory to reserve the mic while the browser is recording. **Speak** pauses hands-free input, records through pauses, and sends one utterance only after **Stop & send**. At five minutes the recording stops and waits for you to send or cancel. Canceling or closing the page releases the mic. A disconnected session expires automatically. Fonsi's audio plays through the Pi speakerphone. The displayed conversation is held in memory by the current voice worker and clears when it restarts. Run selection controls the diagnostics panels independently of the live conversation.

## Report jobs in the voice conversation

Apply `pi/job-routing.patch` from the Pi bot directory and copy `me4_voice_jobs.py` and `pi/voice_reply_guard.py` alongside the bot. Set `ME4_VOICE_JOB_PORT=8017` for the local audio service, or use the port of the same report-job instance the dashboard displays. Update the job server with the branch's `me4_demo_server.py` and `me4_voice_jobs.py`.

Click a session in **Saved sessions** or say “Switch to session two” to change the shared selection. Say “List sessions,” “Which session is active?” or “Which session is running?” to read the same saved records as the dashboard. “What is the active session about?” reads its objective and latest saved instruction. The live voice conversation continues across session selections.

Use “For this session, …” to ask about the selected session’s attached documents. Use a corpus switch to set the scope of subsequent corpus questions. Apply `pi/voice-routing-precedence.patch` to handle local calendar questions before either document route.

## Original AI-221 figures

The Pi RAG adapter reads the original report page PNGs from the authenticated Orin publisher at `192.168.5.11:8765`. Its local service configuration enables `ME4_FIGURE_RECALL`, `ME4_VISION_MODEL` and `ME4_ARTIFACT_URL` and supplies `ME4_ARTIFACT_TOKEN` from an owner-only environment file. Apply `pi/figure-evidence.patch` from the pilot adapter directory so numbered figure questions prioritize the matching source page. The publisher on Orin uses its existing `pilot-token`, with the hash-named PNGs in the `evidence` directory.

Apply `pi/source-figures-tool.patch` from the Pi bot directory and copy `pi/source_figures.py` alongside the bot. The workspace editor's `add_report_source_figures` tool reads the existing pilot manifest and token, verifies each source PNG by SHA-256, and embeds the source pages for Figures 1, 20 and 19 in `report/index.html`. The report keeps a local copy of each published image.

## Boot startup

Install the Pi services in `deploy/pi` as user units. Use `report-stack-readiness.conf` as a drop-in for `me3-local-audio.service` and `report-tasks.conf` as a drop-in for `me3-dashboard.service`. The Pi user manager has linger enabled, so these services start without an SSH login. The report worker uses the same on-disk task database and the voice worker uses the existing on-disk memory database.

Install the Orin publisher from `deploy/orin` and enable the existing Whisper service there. On Windows the **ME3 Dashboard SSH Tunnel** sign-in task runs `deploy/windows/Keep-ME3DashboardTunnel.ps1` to restore port 9010 after SSH disconnects.

The startup greeting plays Fonsi’s original introduction. The separate ready greeting requires the speaker and hands-free input, Whisper, the dashboard and report website, saved-task lookup, read-only memory recall, turn-memory initialization, and a complete cited visual answer through the RAG adapter. Failed checks are logged as `stack_waiting` and retried up to three times after the initial check. If the final retry fails, Fonsi names the remaining blockers when audio is available and logs `stack_readiness_failed`. Successful readiness is logged as `stack_ready`.
