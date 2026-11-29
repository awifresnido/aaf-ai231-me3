import json

RUN = "/dev/shm/voice-agent-diagnostics/9b4528e873/pi-33143.jsonl"
tts = {}
for line in open(RUN):
    try:
        e = json.loads(line)
    except Exception:
        continue
    if e.get("event") != "turn_event":
        continue
    ev = e.get("timing_event")
    turn = e.get("turn")
    f = e.get("fields", {})
    d = tts.setdefault(turn, {})
    if ev == "tts_qwen_first_audio":
        d["tts_at"] = e.get("timing_at")
        d["chars"] = f.get("chars")
    if ev == "bc_no_transcript":
        d["no_tx"] = True
        d["rms"] = f.get("audio_rms_max")
    if ev == "asr_transcript":
        d["asr"] = f.get("since_speech_end_ms")
    if ev in ("route_glm", "route_smalltalk", "route_tool"):
        d["route"] = ev

# apologies are 48-char TTS on the no_tx turns (turn 5: chars=48)
for t in sorted(tts):
    d = tts[t]
    if d.get("no_tx"):
        print(t, d)
