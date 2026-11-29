import json, glob

files = glob.glob("/dev/shm/voice-agent-diagnostics/7ff6c07a3e/pi-*.jsonl")
by_turn = {}
for f in files:
    for line in open(f):
        try:
            e = json.loads(line)
        except Exception:
            continue
        if e.get("event") != "turn_event":
            continue
        f2 = e.get("fields", {})
        ev = f2.get("event")
        turn = e.get("turn")
        at = e.get("at")
        if ev == "classifier_result":
            by_turn.setdefault(turn, {})["cls"] = at
        elif ev == "route_tool":
            d = by_turn.setdefault(turn, {})
            d["tool"] = at
            d["f"] = f2
        elif ev == "asr_transcript":
            by_turn.setdefault(turn, {})["since"] = f2.get("since_speech_end_ms")
for turn, d in sorted(by_turn.items()):
    gap = (d["tool"] - d["cls"]) * 1000 if "cls" in d and "tool" in d else None
    since = d.get("since")
    t = {k: round(v, 3) for k, v in d.get("f", {}).items() if k in ("classifier_s", "mcp_s", "router_s", "extraction_s")}
    print("turn", turn, "cls->tool:", round(gap) if gap else None, "ms; asr_since:", round(since) if since else None, "ms;", t)
