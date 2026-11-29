import json, subprocess

# Turn-memory commits today: how much do they block the loop?
cmd = '''python3 - <<'PY'
import json, glob
# correlate event-loop lag with route_tool gaps in the recent runs
for run in ("9640a56162", "7ff6c07a3e"):
    files = glob.glob("/dev/shm/voice-agent-diagnostics/%s/pi-*.jsonl" % run)
    lags = []
    for f in files:
        for line in open(f):
            try:
                e = json.loads(line)
            except Exception:
                continue
            if e.get("event") == "turn_event":
                f2 = e.get("fields", {})
                if f2.get("event") == "event_loop_lag":
                    lags.append(f2.get("max_lag_ms", 0))
    lags.sort()
    n = len(lags)
    if n:
        print("run", run, "loop-lag n=%d p50=%.0fms p90=%.0fms max=%.0fms" % (n, lags[n//2], lags[int(n*0.9)], lags[-1]))
    else:
        print("run", run, "no lag events")
PY'''
out = subprocess.run(["ssh", "-i", "/opt/data/home/.ssh/id_ed25519", "-o", "IdentitiesOnly=yes",
    "-o", "UserKnownHostsFile=/opt/data/.ssh/known_hosts", "aldwinrpi4@192.168.5.12", cmd],
    capture_output=True, text=True).stdout
print(out)
