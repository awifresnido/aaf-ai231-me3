import json, subprocess

cmd = "grep -a '5bc1876521' ~/voice-agent/me3-local-audio.log | grep -a TURN_TIMING"
out = subprocess.run(["ssh", "-i", "/opt/data/home/.ssh/id_ed25519", "-o", "IdentitiesOnly=yes",
    "-o", "UserKnownHostsFile=/opt/data/.ssh/known_hosts", "aldwinrpi4@192.168.5.12", cmd],
    capture_output=True, text=True).stdout

doc_turns = {}
tool_turns = {}
glm_turns = {}
for line in out.splitlines():
    i = line.find("{")
    try:
        e = json.loads(line[i:])
    except Exception:
        continue
    if e.get("event") != "turn_event":
        continue
    f = e.get("fields", {})
    ev = e.get("timing_event")
    turn = e.get("turn")
    if ev in ("route_document_answer", "document_answer_ready", "document_answer_cancelled"):
        d = doc_turns.setdefault(turn, {})
        if ev == "route_document_answer":
            d["routed_at"] = e.get("at")
        elif ev == "document_answer_ready":
            d["ready_at"] = e.get("at")
        elif ev == "document_answer_cancelled":
            d["cancelled"] = True
    elif ev == "route_tool":
        tool_turns[turn] = f.get("tool")
    elif ev == "route_glm":
        glm_turns[turn] = True

print("== DOCUMENT (RAG) TURNS ==")
print(" turns that routed to document answer:", len(doc_turns))
doc_ready = [(t, d.get("ready_at"), d.get("routed_at")) for t, d in sorted(doc_turns.items())
             if d.get("ready_at")]
cancelled = [t for t, d in sorted(doc_turns.items()) if d.get("cancelled")]
print(" completed (document_answer_ready):", len(doc_ready))
print(" cancelled/interrupted:", len(cancelled), cancelled)
print()
print(" turn: ready Xms after route start")
for t, ready, routed in doc_ready:
    if routed:
        print("  turn %s: %d ms" % (t, (ready - routed) * 1000))

print()
print("== TOOL TURNS: %d" % len(tool_turns))
print("  tools hit:", sorted(set(tool_turns.values())))
print("  counts:", {t: sum(1 for v in tool_turns.values() if v == t) for t in sorted(set(tool_turns.values()))})

print("== GLM TURNS: %d" % len(glm_turns))
