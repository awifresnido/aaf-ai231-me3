import json

RUN = "/dev/shm/voice-agent-diagnostics/9b4528e873/pi-33143.jsonl"
count = 0
late = []
for line in open(RUN):
    try:
        e = json.loads(line)
    except Exception:
        continue
    if e.get("event") != "turn_event":
        continue
    f = e.get("fields", {})
    if f.get("event") == "asr_transcript":
        count += 1
        d = f.get("since_speech_end_ms")
        if d is not None and d > 2000:
            late.append((e.get("turn"), round(d), f.get("chars")))

print(f"total asr_transcript: {count}")
print("late (>2000ms):", late)
