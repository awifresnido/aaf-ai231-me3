import json

RUN = "9b4528e873"
by_turn = {}
for line in open(f"/dev/shm/voice-agent-diagnostics/{RUN}/pi-33143.jsonl"):
    try:
        e = json.loads(line)
    except Exception:
        continue
    if e.get("event") != "turn_event":
        continue
    f = e.get("fields", {})
    ev = f.get("event")
    d = by_turn.setdefault(e.get("turn"), {})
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
    print(f"turn {turn}: user->bot={round(d['user_bot_s']*1000)}ms "
          f"asr_delay={d.get('asr_delay') and round(d['asr_delay'])}ms route={route} "
          f"router={f'{rs:.2f}s' if rs else '-'} no_transcript={d.get('no_transcript', False)}")
