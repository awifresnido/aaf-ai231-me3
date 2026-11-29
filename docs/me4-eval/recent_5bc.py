import json, glob

by_turn = {}
for f in glob.glob("/dev/shm/voice-agent-diagnostics/5bc1876521/pi-*.jsonl"):
    for line in open(f):
        try:
            e = json.loads(line)
        except Exception:
            continue
        if e.get("event") != "turn_event":
            continue
        ev = e.get("timing_event")
        turn = e.get("turn")
        f2 = e.get("fields", {})
        d = by_turn.setdefault(turn, {})
        if ev == "asr_transcript":
            d["asr"] = f2.get("since_speech_end_ms")
        elif ev == "route_tool":
            d["tool"] = f2.get("tool")
            d["router_s"] = f2.get("router_s")
            d["mcp_s"] = f2.get("mcp_s")
        elif ev == "route_glm":
            d["route"] = "GLM"
        elif ev == "route_smalltalk":
            d["route"] = "smalltalk"
        elif ev == "bc_no_transcript":
            d["no_tx"] = True
            d["rms"] = f2.get("audio_rms_max")
        elif ev == "native_user_bot_latency":
            d["ub"] = f2.get("seconds")
        elif ev == "event_loop_lag":
            d["lag"] = f2.get("lag_ms")

for turn, d in sorted(by_turn.items()):
    if "ub" not in d:
        continue
    route = d.get("route") or ("tool:" + d["tool"] if d.get("tool") else "?")
    rs = d.get("router_s")
    rs_s = "%.2fs" % rs if rs else "-"
    mcp = d.get("mcp_s")
    mcp_s = "%.3fs" % mcp if mcp else "-"
    lag = d.get("lag")
    print(f"turn {turn}: user->bot={round(d['ub']*1000)}ms asr={d.get('asr') and round(d['asr'])}ms "
          f"route={route} router={rs_s} mcp={mcp_s} lag={lag and round(lag)}ms no_tx={d.get('no_tx', False)}")
