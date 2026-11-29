import json, subprocess

RUN = "9b4528e873"

def sh(cmd):
    return subprocess.run(["ssh", "-i", "/opt/data/home/.ssh/id_ed25519", "-o", "IdentitiesOnly=yes",
        "-o", "UserKnownHostsFile=/opt/data/.ssh/known_hosts", "aldwinrpi4@192.168.5.12", cmd],
        capture_output=True, text=True).stdout

out = sh(f"grep -a '{RUN}' ~/voice-agent/me3-local-audio.log | grep -a TURN_TIMING")

by_turn = {}
for line in out.splitlines():
    i = line.find("{")
    try:
        e = json.loads(line[i:])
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
