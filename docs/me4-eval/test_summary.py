import json, subprocess

cmd = "grep -a '9b4528e873' ~/voice-agent/me3-local-audio.log | grep -a TURN_TIMING"
out = subprocess.run(["ssh", "-i", "/opt/data/home/.ssh/id_ed25519", "-o", "IdentitiesOnly=yes",
    "-o", "UserKnownHostsFile=/opt/data/.ssh/known_hosts", "aldwinrpi4@192.168.5.12", cmd],
    capture_output=True, text=True).stdout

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
    turn = e.get("turn")
    if ev == "route_tool":
        print(f"turn {turn} TOOL {f.get('tool')}: router={f.get('router_s')}s mcp={f.get('mcp_s')}s total={f.get('router_s')}")
    elif ev == "native_user_bot_latency":
        print(f"turn {turn} USER->BOT {f.get('seconds')}s")
    elif ev == "bc_no_transcript":
        print(f"turn {turn} NO-TRANSCRIPT rms={f.get('audio_rms_max')} waited={f.get('waited_s')}s")
    elif ev == "event_loop_lag":
        print(f"turn {turn} LOOP-LAG {f.get('lag_ms')}ms")
