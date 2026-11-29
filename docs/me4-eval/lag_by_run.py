import json, glob

for run in ("a407c57b61", "7ff6c07a3e", "9b4528e873"):
    files = glob.glob(f"/dev/shm/voice-agent-diagnostics/{run}/pi-*.jsonl")
    vals = []
    for f in files:
        for line in open(f):
            try:
                e = json.loads(line)
            except Exception:
                continue
            if e.get("event") == "event_loop_lag":
                vals.append(e.get("lag_ms", 0))
    vals.sort()
    n = len(vals)
    if n:
        print(f"{run}: n={n} p50={vals[n//2]:.0f}ms p90={vals[int(n*0.9)]:.0f}ms max={vals[-1]:.0f}ms")
    else:
        print(f"{run}: no lag events")
