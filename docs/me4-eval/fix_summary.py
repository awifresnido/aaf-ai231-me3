src=open('/opt/data/projects/me3/docs/me4-handoff-log.md').read()

# The heredoc has a mangled section: it repeated "pathn2. vad_stop_secs..." and duplicated
# the accomplishments list inside the open-items section. Repair by rebuilding the summary block.
bad_start = src.find("## 2026-11-29 17:00")
bad_end = src.find("4. Add a no-transcript-for-N-turns detector")
assert bad_start >= 0 and bad_end > bad_start
# find the actual end of the duplicated block: after the mangled "pathn2..." the list restarts,
# so cut everything from bad_start to the end of the file and rewrite cleanly.
clean = src[:bad_start]
new_block = """## 2026-11-29 17:00 - Session summary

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
"""
open('/opt/data/projects/me3/docs/me4-handoff-log.md', 'w').write(clean + new_block)
print("summary block rebuilt cleanly")
