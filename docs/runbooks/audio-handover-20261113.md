# Pi voice agent audio handover — 2026-11-13

## Current tested state

The Pi at 192.168.5.12 runs the local audio bot on the JOUNIVO JV801P. The startup helper sets the PulseAudio default source and sink to `voice_agent_aec_source` and `voice_agent_aec_sink` and sets the AEC source volume to 100%. This changes the user session's global PulseAudio defaults. The AEC module uses WebRTC with `analog_gain_control=0 digital_gain_control=0`. The live service also has physical PCM at 60%, pacat requested latency 60 ms, and `BARGE_IN_VAD_BYPASS=0`. Normal VAD interruptions remain enabled; bypassing the RMS trigger may make barge-in less responsive.

The Pi currently achieves these settings using `pacat-latency.conf` and `zzz-barge-safety.conf`; the tracked `deploy/pi/me3-local-audio.service.d/zzz-tested-audio.conf` consolidates them. To install it, copy it into `~/.config/systemd/user/me3-local-audio.service.d/` on the Pi, run `systemctl --user daemon-reload`, then restart `me3-local-audio`. Check other later-sorting drop-ins and environment files for overrides. Do not copy secrets into the repository.

At the last check, the bot's 16 kHz mono capture was attached to the AEC source and pacat playback to its sink. Deepgram streaming was the active speech recognizer. A test included successful commands with local music playing, including skip, volume reduction, and stop. User reported it sounded fine. This is evidence for those conditions, not proof of reliable full-duplex barge-in or echo cancellation at all levels.

## Measurements and limits

With the bot stopped, the same four-second speech clip was played three times at each requested pacat latency. The raw JV801P source and filtered source, both at 100%, were captured simultaneously in memory. Full-capture RMS raw / filtered and reduction were: 60 ms: 841.5 / 577.8, 3.27 dB; 150 ms: 836.4 / 794.7, 0.44 dB; 250 ms: 867.8 / 816.5, 0.53 dB. These are indicative level comparisons, not calibrated ERLE or a double-talk test. The November 1 test reported about 16.9 dB with different conditions; direct comparisons are limited. The hypothesis that 150 ms exceeds an AEC filter tail has not been established.

A quiet-room test at 60 ms with the RMS bypass enabled showed false interruption events; disabling that bypass stopped those specific events in the subsequent test. It did not prove the echo was removed. The old startup helper checked that AEC devices existed but did not ensure their live routing. A reboot occurred on November 12; whether it changed the routing is unknown. PulseAudio 17 rejected the tested `delay_agnostic` and `extended_filter` options. Do not infer that the older AEC tests were invalid: their runbook documented live stream attachment and simultaneous raw/filtered measurement.

## Intermittent missing transcript

Some turns detect speech without producing an ASR transcript. The no-transcript timeout asks the user to repeat after about five seconds. On November 13 the timeout was changed to wait for earlier playback to drain instead of sending an interruption that could cut off its own apology; a live no-transcript turn subsequently showed no playback flush. The underlying ASR cause remains unconfirmed. Inspect and preserve live changes before syncing or deploying repository files.

## Handover prompt for Hermes

> Continue troubleshooting the ME3 Pi voice agent at 192.168.5.12. Read `docs/runbooks/audio-handover-20261113.md` and inspect the live configuration and uncommitted-on-Pi application changes before modifying anything. Current practical baseline: AEC source/sink routed as PulseAudio defaults, AEC source 100%, physical PCM 60%, pacat 60 ms, RMS barge-in bypass disabled, Deepgram streaming. Commands worked while local music played in a user test. Preserve that baseline and the live five-second no-transcript guard. The AEC reduction was only about 3.3 dB at 60 ms in our repeated-clip test; investigate with controlled matched measurements, without assuming a specific AEC filter length or that a November 12 reboot caused the issue. Verify normal interruption and near-end speech as well as quiet-room echo, and report evidence and tradeoffs before declaring the echo fixed. Do not overwrite the live bot/backchannel files with the repository versions without comparing them first.
