import json, glob

RUN = "5bc1876521"
files = glob.glob(f"/dev/shm/voice-agent-diagnostics/{RUN}/pi-*.jsonl")
print("files:", files)
for f in files:
    count = 0
    for line in open(f):
        try:
            e = json.loads(line)
        except Exception:
            continue
        if e.get("event") == "turn_event":
            count += 1
    print(f"  {f}: {count} turn_events")
