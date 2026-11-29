import base64, subprocess

K = "/opt/data/home/.ssh/id_ed25519"
KH = "/opt/data/.ssh/known_hosts"

SCRIPT = '''#!/bin/bash
# Turn-by-turn latency report for a Pi voice-agent run.
# Usage: 50q_report.sh <run-id>   (default = latest run)
RUN=${1:-$(ls -t /dev/shm/voice-agent-diagnostics/ | head -1)}
D=/dev/shm/voice-agent-diagnostics/$RUN
[ -d "$D" ] || { echo "no diagnostics dir: $D"; exit 1; }

python3 - "$RUN" <<'PY'
import json, glob, statistics as st, sys

RUN = sys.argv[1]
files = glob.glob("/dev/shm/voice-agent-diagnostics/%s/pi-*.jsonl" % RUN)
turns = {}
for f in files:
    for line in open(f):
        try:
            e = json.loads(line)
        except Exception:
            continue
        if e.get("event") != "turn_event":
            continue
        f2 = e.get("fields", {})
        ev = e.get("timing_event") or f2.get("event")
        turn = e.get("turn")
        d = turns.setdefault(turn, {})
        if ev == "asr_transcript":
            d["asr_delay_ms"] = round(f2.get("since_speech_end_ms") or 0)
        elif ev == "classifier_result":
            d["classifier_ms"] = round((f2.get("classifier_s") or 0) * 1000)
        elif ev == "route_tool":
            d["route"] = "tool:" + str(f2.get("tool"))
            d["router_ms"] = round((f2.get("router_s") or 0) * 1000)
            d["mcp_ms"] = round((f2.get("mcp_s") or 0) * 1000)
        elif ev == "route_glm":
            d["route"] = "GLM"
        elif ev == "route_smalltalk":
            d["route"] = "smalltalk"
        elif ev == "bc_no_transcript":
            d["no_transcript"] = True
            d["rms"] = f2.get("audio_rms_max")
        elif ev == "event_loop_lag":
            d["lag_ms"] = round(f2.get("lag_ms") or 0)
        elif ev == "native_user_bot_latency":
            d["user_to_audio_ms"] = round((f2.get("seconds") or 0) * 1000)

print("== run %s: %d turns" % (RUN, len(turns)))
print("%-6s %-8s %-30s %8s %10s %8s %8s %9s" % (
    "turn", "asr_ms", "route", "cls_ms", "router_ms", "mcp_ms", "lag_ms", "total_ms"))
for turn, d in sorted(turns.items()):
    if "user_to_audio_ms" not in d:
        continue
    route = d.get("route", "?")
    print("%-6s %-8s %-30s %8s %10s %8s %8s %9s" % (
        turn,
        d.get("asr_delay_ms", "-"),
        route,
        d.get("classifier_ms", "-"),
        d.get("router_ms", "-"),
        d.get("mcp_ms", "-"),
        d.get("lag_ms", "-"),
        d.get("user_to_audio_ms", "-")))
    if d.get("no_transcript"):
        print("       !! NO TRANSCRIPT (rms %s) - STT stream silent" % d.get("rms"))

def agg(key):
    vals = sorted(d[key] for d in turns.values() if key in d)
    if not vals:
        print("== " + key + ": no data")
        return
    n = len(vals)
    p90 = vals[int(n * 0.9)] if n >= 10 else vals[-1]
    print("== %s: n=%d p50=%d p90=%d max=%d" % (key, n, vals[n // 2], p90, vals[-1]))

agg("asr_delay_ms")
agg("lag_ms")
agg("user_to_audio_ms")
tool = sorted(d["router_ms"] for d in turns.values() if "router_ms" in d)
if tool:
    print("== tool router: n=%d p50=%d max=%d" % (len(tool), tool[len(tool)//2], tool[-1]))
late = [(t, d.get("asr_delay_ms")) for t, d in sorted(turns.items())
        if d.get("asr_delay_ms", 0) > 2000]
if late:
    print("== LATE ASR finals (>2s):", late)
notx = [(t, d.get("rms")) for t, d in sorted(turns.items()) if d.get("no_transcript")]
if notx:
    print("== NO-TRANSCRIPT turns:", notx)
PY
'''

b64 = base64.b64encode(SCRIPT.encode()).decode()
r = subprocess.run(["ssh", "-i", K, "-o", "IdentitiesOnly=yes", "-o", "UserKnownHostsFile=" + KH,
    "aldwinrpi4@192.168.5.12",
    "mkdir -p ~/ai221-eval && echo " + b64 + " | base64 -d > ~/ai221-eval/50q_report.sh && chmod +x ~/ai221-eval/50q_report.sh && echo deployed && bash -n ~/ai221-eval/50q_report.sh && echo syntax-ok"],
    capture_output=True, text=True)
print(r.stdout, r.stderr)
