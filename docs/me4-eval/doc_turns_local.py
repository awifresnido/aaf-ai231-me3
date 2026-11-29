import json
from collections import Counter

RUN = "/opt/data/projects/me3/docs/me4-eval/run5bc.jsonl"
doc_turns = {}
tool_turns = []
glm_turns = []
smalltalk_turns = []

for line in open(RUN):
    try:
        e = json.loads(line)
    except Exception:
        continue
    if e.get("event") != "turn_event":
        continue
    ev = e.get("timing_event")
    turn = e.get("turn")
    f = e.get("fields", {})
    if ev == "route_document_answer":
        d = doc_turns.setdefault(turn, {"routed_at": e.get("at")})
    elif ev == "document_answer_ready":
        d = doc_turns.setdefault(turn, {})
        d["ready_at"] = e.get("at")
    elif ev == "document_answer_cancelled":
        d = doc_turns.setdefault(turn, {})
        d["cancelled"] = True
    elif ev == "route_tool":
        tool_turns.append((turn, f.get("tool"), f.get("router_s"), f.get("mcp_s")))
    elif ev == "route_glm":
        glm_turns.append(turn)
    elif ev == "route_smalltalk":
        smalltalk_turns.append(turn)

print("== DOCUMENT (RAG) TURNS ==")
print(" turns routed to document answer:", len(doc_turns))
completed = []
cancelled = []
for t, d in sorted(doc_turns.items()):
    if "ready_at" in d and "routed_at" in d:
        completed.append((t, (d["ready_at"] - d["routed_at"]) * 1000))
    if d.get("cancelled"):
        cancelled.append(t)
print(" completed (document_answer_ready):", len(completed))
for t, ms in completed:
    print("  turn %s: %d ms from route to ready" % (t, ms))
print(" cancelled/interrupted:", len(cancelled), cancelled)

print()
print("== TOOL TURNS: %d" % len(tool_turns))
tools = Counter(t for _, t, _, _ in tool_turns)
print(" tools hit:", dict(tools))
routers = sorted(r for _, _, r, _ in tool_turns if r)
mcps = sorted(m for _, _, _, m in tool_turns if m)
if routers:
    print(" router_ms: n=%d p50=%d max=%d" % (len(routers), routers[len(routers)//2], routers[-1]))
if mcps:
    print(" mcp_ms: n=%d p50=%d max=%d" % (len(mcps), mcps[len(mcps)//2], mcps[-1]))

print()
print("== GLM TURNS: %d" % len(glm_turns))
print("== SMALLTALK TURNS: %d" % len(smalltalk_turns))
