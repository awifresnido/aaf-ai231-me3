#!/bin/bash
# Turn-by-turn latency report for a Pi voice-agent run (diagnostics JSONL).
# Usage: 50q_report.sh <run-id>   (or default = latest run)
# Reads /dev/shm/voice-agent-diagnostics/<run>/pi-*.jsonl and prints a
# per-turn latency table: VAD->ASR delay, classifier time, route, tool
# router/MCP time, event-loop lag, user->audio total.

RUN=${1:?Usage: 50q_report.sh <run-id>}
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

print(f"== run {RUN}: {len(turns)} turns")
print("%-6s %-9s %-28s %8s %8s %8s %8s %8s" % (
    "turn", "asr_ms", "route", "cls_ms", "router_ms", "mcp_ms", "lag_ms", "total_ms"))
for turn, d in sorted(turns.items()):
    if "user_to_audio_ms" not in d:
        continue
    route = d.get("route", "?")
    print("%-6s %-9s %-28s %8s %8s %8s %8s %8s" % (
        turn,
        d.get("asr_delay_ms", "-"),
        route,
        d.get("classifier_ms", "-"),
        d.get("router_ms", "-") if "router_ms" in d else "-",
        d.get("mcp_ms", "-") if "mcp_ms" in d else "-",
        d.get("lag_ms", "-"),
        d.get("user_to_audio_ms", "-")))
    if d.get("no_transcript"):
        print("       !! no transcript (rms %s) - STT stream dropped?" % d.get("rms"))

# aggregates
def agg(key, flt=None):
    vals = [d[key] for d in turns.values() if key in d and (flt is None or flt(d))]
    return (len(vals), round(st.median(vals)) if vals else None,
            round(st.quantiles(vals, n=10)[8]) if len(vals) >= 10 else None,
            max(vals) if vals else None)

for key, label in (("asr_delay_ms", "VAD->ASR final"),
                   ("lag_ms", "event-loop lag"),
                   ("user_to_audio_ms", "user->audio total")):
    n, p50, p90, mx = agg(key)
    print(f"== {label}: n={n} p50={p50} p90={p90} max={mx}")
tool = [d for d in turns.values() if d.get("route", "").startswith("tool:")]
if tool:
    rt = sorted(round(d["router_ms"]) for d in tool if "router_ms" in d)
    print(f"== tool turns: n={len(tool)} router p50={rt[len(rt)//2]}ms max={rt[-1]}ms")
late = [(t, d.get("asr_delay_ms")) for t, d in sorted(turns.items())
        if d.get("asr_delay_ms", 0) > 2000]
if late:
    print("== LATE ASR finals (>2s):", late)
notx = [(t, d.get("rms")) for t, d in sorted(turns.items()) if d.get("no_transcript")]
if notx:
    print("== NO-TRANSCRIPT turns:", notx)
PY
