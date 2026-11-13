# Hermes handover: voice turns and web search, 13 November 2026

The Pi is `rpi4` / `192.168.5.12` and the Jetson is `192.168.5.11`. Inspect the live files and system state before making changes; do not overwrite unrelated configuration or credentials. The deployment uses the AEC source/sink, filtered source volume 100%, physical PCM 60%, pacat latency 60 ms, RMS barge-in bypass disabled, and Deepgram streaming ASR. Normal VAD interruptions remain enabled. See `audio-handover-20261113.md` for the audio history.

## Turn-state fix

The no-transcript fallback previously reset the transcript flag at VAD stop. A `TranscriptionFrame` arriving before that stop was forgotten, so the bot answered and then asked the user to repeat. The updated `pi/backchannel.py` preserves that state across VAD stop and resets it at VAD speech start; it also skips the fallback if an answer playback burst follows the filler. A no-transcript event records metadata only: input audio frame count and peak RMS, interim-frame count and transcription-frame count; no audio or transcript content is added by this diagnostic.

Seven focused cases were executed on the Pi using its Pipecat venv, including transcript before/after VAD stop, an empty subsequent turn, a played answer, new speech, and fallback playback ordering. They were invoked directly because pytest is not installed in the Pi venv. In live run `c6787045ae`, a time question was transcribed and answered without a redundant fallback. In live run `13a3c0d339` a nonverbal sound produced `bc_no_transcript` at 12:17:44 with 16 input frames, max RMS 3361.4, zero interim/transcription frames, and the apology synthesized without a logged interruption flush. The diagnostics do not determine whether a missing transcript was noise, ASR, or another issue. Confirm near-end speech and multi-segment turns in further live tests.

## Web-search safeguards

The bot previously called `search` with no query and `fetch_content` with no URL, then repeated failed calls. The OnIt schemas now require those arguments. `ContextManagedLLM` disables tools for a completion after four search/fetch calls in the current user turn and restores the prior tool choice afterward. Unit-level checks passed on the Pi; a real NVIDIA news request used a populated query and URLs and returned an answer after three web calls. The storm-query path and actual provider compliance at the four-call limit have not been verified live. One news answer relied on a search snippet even though fetching that page failed: do not treat the safeguard as verification of factual accuracy. Prefer official sources and explicitly acknowledge unavailable or unverified information.

## Echo and remaining questions

The no-transcript fixes do not solve residual echo, false VAD events, missed recognition, or all playback cutoffs. A further in-memory raw-versus-filtered repeated-clip measurement showed about 6.4 dB RMS reduction in that sample; earlier matched settings showed about 3.3 dB. A cross-correlation peak was obtained but the independently started capture streams were not synchronized, so it is not a valid physical echo-delay measurement. Do not claim 20 dB or that an AEC filter length is the proven cause. Design a synchronized reference/capture measurement, then test quiet playback, near-end speech, and genuine interruptions without degrading speech recognition.

The Mac/phone-hotspot classroom checklist is `classroom-demo-mac-hotspot.md`; it may remain uncommitted. Pi and Jetson use static wired addresses; the Pi's VPN, DGX TTS, and Deepgram still require working network access. Rehearse the exact power, switch, hotspot, SSH, and remote-service setup.

## Copyable prompt

> Please continue with the ME3 voice agent on the Pi. Read `docs/runbooks/hermes-handover-20261113-turns.md` and `audio-handover-20261113.md`, then inspect live state and preserve existing changes. The no-transcript turn-state and web-tool schema/retry fixes are deployed and have focused tests, but a storm query and provider-enforced retry cap still need a live end-to-end test. Investigate genuinely missing transcripts using the metadata-only counters; do not assume every VAD event is speech. Continue echo work with synchronized reference and microphone capture plus quiet-room, near-end, and intentional interruption tests. Preserve the current working audio settings until an alternative is measured and user-tested. Check the exact classroom Ethernet/hotspot configuration before demo day and report observed behavior and limitations.
