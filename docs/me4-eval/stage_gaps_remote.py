import json, subprocess

PY = '''
import json, glob
for run in ("3b84986964", "9640a56162", "7ff6c07a3e"):
    files = glob.glob("/dev/shm/voice-agent-diagnostics/%s/pi-*.jsonl" % run)
    if not files:
        print(run, "no diagnostics")
        continue
    by_turn = {}
    for f in files:
        for line in open(f):
            if "turn_event" not in line:
                continue
            try:
                e = json.loads(line)
            except Exception:
                continue
            fields = e.get("fields", {})
            ev = fields.get("event")
            turn = e.get("turn")
            if ev == "classifier_result":
                by_turn.setdefault(turn, {})["cls"] = e.get("at")
            elif ev == "route_tool":
                d = by_turn.setdefault(turn, {})
                d["tool"] = e.get("at")
                d["fields"] = fields
            elif ev == "asr_transcript":
                by_turn.setdefault(turn, {})["since_speech"] = fields.get("since_speech_end_ms")
    print("== run", run)
    for turn, d in sorted(by_turn.items()):
        gap = None
        if "cls" in d and "tool" in d:
            gap = (d["tool"] - d["cls"]) * 1000
        since = d.get("since_speech")
        timings = {k: round(v, 3) for k, v in d.get("fields", {}).items()
                   if k in ("classifier_s", "extraction_s", "mcp_s", "router_s")}
        print("  turn %s: cls->tool=%sms asr_since_speech=%sms %s" % (turn, gap and round(gap), since and round(since), timings))
'''

cmd = "python3 -c " + json.dumps(PY)
out = subprocess.run(["ssh", "-i", "/opt/data/home/.ssh/id_ed25519", "-o", "IdentitiesOnly=yes",
    "-o", "UserKnownHostsFile=/opt/data/.ssh/known_hosts", "aldwinrpi4@192.168.5.12", cmd],
    capture_output=True, text=True).stdout
print(out)
