import json

RUN = "/dev/shm/voice-agent-diagnostics/9b4528e873/pi-33143.jsonl"
by_turn = {}
for line in open(RUN):
    try:
        e = json.loads(line)
    except Exception:
        continue
    if e.get("event") != "turn_event":
        continue
    f = e.get("fields", {})
    ev = f.get("event")
    turn = e.get("turn")
    d = by_turn.setdefault(turn, {})
    if ev == "asr_transcript":
        d["asr_delay"] = f.get("since_speech_end_ms")
    elif ev == "route_tool":
        d["tool"] = f.get("tool")
        d["router_s"] = f.get("router_s")
    elif ev == "route_glm":
        d["route"] = "GLM"
    elif ev == "route_smalltalk":
        d["route"] = "smalltalk"
    elif ev == "bc_no_transcript":
        d["no_transcript"] = True
        d["rms"] = f.get("audio_rms_max")
    elif ev == "native_user_bot_latency":
        d["user_bot_s"] = f.get("seconds")

for turn, d in sorted(by_turn.items()):
    if "user_bot_s" not in d:
        continue
    route = d.get("route") or ("tool:" + d["tool"] if d.get("tool") else "?")
    rs = d.get("router_s")
    rs_s = "%.2fs" % rs if rs else "-"
    ad = round(d["asr_delay"]) if d.get("asr_delay") else None
    print("turn", turn, "user->bot", round(d["user_bot_s"] * 1000), "ms asr_delay", ad, "ms route", route, "router", rs_s, "no_transcript", d.get("no_transcript", False))
