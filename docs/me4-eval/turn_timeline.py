import json, subprocess

out = subprocess.run(["ssh", "-i", "/opt/data/home/.ssh/id_ed25519", "-o", "IdentitiesOnly=yes",
    "-o", "UserKnownHostsFile=/opt/data/.ssh/known_hosts", "aldwinrpi4@192.168.5.12",
    "grep -a '7ff6c07a3e' ~/voice-agent/me3-local-audio.log | grep -a TURN_TIMING"],
    capture_output=True, text=True).stdout

EVENTS = ("vad_stop", "asr_transcript", "routing_context_ready", "classifier_result",
          "route_tool", "bc_fired", "first_playback_write", "bot_started", "tts_qwen_first_audio")
prev = None
turn = None
for line in out.splitlines():
    i = line.find("{")
    try:
        e = json.loads(line[i:])
    except Exception:
        continue
    ev = e.get("event")
    if ev not in EVENTS:
        continue
    at = e.get("at") or 0
    if e.get("turn") != turn:
        turn = e.get("turn")
        prev = None
        print(f"--- turn {turn} ---")
    d = f"+{(at-prev)*1000:.0f}ms" if prev else ""
    print(f"  {ev:24} {d}")
    prev = at
