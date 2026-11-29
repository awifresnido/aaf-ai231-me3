import json

vals = []
for line in open("/dev/shm/voice-agent-diagnostics/7ff6c07a3e/pi-29371.jsonl"):
    try:
        e = json.loads(line)
    except Exception:
        continue
    if e.get("event") == "turn_event" and e.get("timing_event") == "event_loop_lag":
        vals.append(e.get("lag_ms", 0))
vals.sort()
n = len(vals)
if n:
    print(f"loop-lag n={n} p50={vals[n//2]:.0f}ms p90={vals[int(n*0.9)]:.0f}ms max={vals[-1]:.0f}ms")
    print("stalls >200ms:", [round(v) for v in vals if v > 200])
else:
    print("no lag events with timing_event field")
