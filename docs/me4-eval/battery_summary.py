import json

RUN = "/tmp/pi35735.jsonl"
turns = {}
loop_lags = []

for line in open(RUN):
    try:
        e = json.loads(line)
    except Exception:
        continue
    if e.get("event") != "turn_event":
        continue
    ev = e.get("timing_event")
    turn = e.get("turn")
    f2 = e.get("fields", {})
    d = turns.setdefault(turn, {})
    if ev == "asr_transcript":
        d["asr_delay_ms"] = f2.get("since_speech_end_ms")
    elif ev == "classifier_result":
        d["classifier_ms"] = f2.get("classifier_s")
    elif ev == "route_tool":
        d["route"] = "tool:" + str(f2.get("tool"))
        d["router_s"] = f2.get("router_s")
        d["mcp_s"] = f2.get("mcp_s")
    elif ev == "route_glm":
        d["route"] = "GLM"
    elif ev == "route_smalltalk":
        d["route"] = "smalltalk"
    elif ev == "bc_no_transcript":
        d["no_transcript"] = True
        d["rms"] = f2.get("audio_rms_max")
    elif ev == "native_user_bot_latency":
        d["user_bot_s"] = f2.get("seconds")
    elif ev == "event_loop_lag":
        loop_lags.append(f2.get("lag_ms") or 0)

def fmt(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return "no data"
    vals.sort()
    n = len(vals)
    p50 = vals[n // 2]
    p90 = vals[int(n * 0.9)] if n >= 10 else vals[-1]
    return "n=%d p50=%.0fms p90=%.0fms max=%.0fms" % (n, p50, p90, vals[-1])

print("== LATENCY AGGREGATES ==")
print(" turns with user->audio: %d of %d" % (
    sum(1 for d in turns.values() if d.get("user_bot_s")), len(turns)))
print(" user->audio total:", fmt([(d.get("user_bot_s") or 0) * 1000 for d in turns.values()]))
print(" VAD->ASR final:", fmt([d.get("asr_delay_ms") for d in turns.values()]))
print(" Laya classifier:", fmt([(d.get("classifier_ms") or 0) * 1000 for d in turns.values()]))

tool = [d for d in turns.values() if d.get("route", "").startswith("tool:")]
print(" tool router total:", fmt([(d.get("router_s") or 0) * 1000 for d in tool]))
print(" tool MCP RPC:", fmt([(d.get("mcp_s") or 0) * 1000 for d in tool]))

glm = [d for d in turns.values() if d.get("route") == "GLM"]
print(" GLM turns user->audio:", fmt([(d.get("user_bot_s") or 0) * 1000 for d in glm]))

if loop_lags:
    print(" event-loop lag:", fmt(loop_lags))
else:
    print(" event-loop lag: NO EVENTS (clean)")

print()
print("== NO-TRANSCRIPT TURNS ==")
notx = [(t, d.get("rms", 0)) for t, d in sorted(turns.items()) if d.get("no_transcript")]
real = [(t, r) for t, r in notx if r > 1000]
quiet = [(t, r) for t, r in notx if r <= 1000]
print(" total: %d, real-speech drops (rms>1000): %d, quiet/silence: %d" % (
    len(notx), len(real), len(quiet)))
for t, r in real:
    print("  REAL-SPEECH DROP turn %s: rms=%.0f" % (t, r))

print()
print("== ROUTE DISTRIBUTION ==")
routes = {}
for d in turns.values():
    r = d.get("route", "?")
    routes[r] = routes.get(r, 0) + 1
for k, v in sorted(routes.items(), key=lambda x: -x[1]):
    print("  %-30s %d" % (k, v))

print()
print("== ACCURACY: real-speech turns where the whole utterance was dropped ==")
no_answer = [t for t, d in sorted(turns.items())
             if d.get("no_transcript") and d.get("rms", 0) > 1000]
print(" dropped:", no_answer)
