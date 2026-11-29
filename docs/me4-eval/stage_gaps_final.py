import json, glob

for run in ("9640a56162", "7ff6c07a3e"):
    by_turn = {}
    for f in glob.glob(f"/dev/shm/voice-agent-diagnostics/{run}/pi-*.jsonl"):
        for line in open(f):
            try:
                e = json.loads(line)
            except Exception:
                continue
            if e.get("event") != "turn_event":
                continue
            fields = e.get("fields", {})
            ev = fields.get("event")
            turn = e.get("turn")
            if ev == "classifier_result":
                by_turn.setdefault(turn, {})["cls"] = e.get("at")
            elif ev == "route_tool":
                d = by_turn.setdefault(turn, {})
                d["tool"] = e.get("at")
                d["stages"] = fields
            elif ev == "asr_transcript":
                by_turn.setdefault(turn, {})["since"] = fields.get("since_speech_end_ms")
            elif ev == "native_user_bot_latency":
                by_turn.setdefault(turn, {})["user_bot"] = fields.get("seconds")
    print(f"== run {run}")
    for turn, d in sorted(by_turn.items()):
        gap = (d["tool"] - d["cls"]) * 1000 if "cls" in d and "tool" in d else None
        stages = {k: round(v, 3) for k, v in d.get("stages", {}).items() if isinstance(v, (int, float))}
        print(f"  turn {turn}: cls->tool={gap and round(gap)}ms asr_since={round(d.get('since') or 0)}ms "
              f"user->bot={round((d.get('user_bot') or 0)*1000)}ms stages={stages}")
