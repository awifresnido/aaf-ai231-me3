import json
from collections import Counter

doc = {}
tools = []
glm = []
smalltalk = []

for line in open("/tmp/run5bc.log"):
    i = line.find("{")
    try:
        e = json.loads(line[i:])
    except Exception:
        continue
    if e.get("event") != "turn_event":
        continue
    ev = e.get("timing_event")
    turn = e.get("turn")
    f = e.get("fields", {})
    if ev == "route_document_answer":
        d = doc.setdefault(turn, {})
        d["routed"] = e.get("at")
    elif ev == "document_answer_ready":
        d = doc.setdefault(turn, {})
        d["ready"] = e.get("at")
    elif ev == "document_answer_cancelled":
        d = doc.setdefault(turn, {})
        d["cancelled"] = True
    elif ev == "route_tool":
        tools.append((turn, f.get("tool"), f.get("router_s"), f.get("mcp_s")))
    elif ev == "route_glm":
        glm.append(turn)
    elif ev == "route_smalltalk":
        smalltalk.append(turn)

print("DOC ROUTES:", len(doc))
comp = [(t, (d["ready"] - d["routed"]) * 1000) for t, d in sorted(doc.items()) if "ready" in d and "routed" in d]
canc = [t for t, d in sorted(doc.items()) if d.get("cancelled")]
print("DOC COMPLETED:", len(comp))
for t, ms in comp:
    print("  turn", t, ":", round(ms), "ms")
print("DOC CANCELLED:", len(canc), canc)
print("TOOL TURNS:", len(tools))
cnt = Counter(t for _, t, _, _ in tools)
print("  tools hit:", dict(cnt))
routers = sorted(r for _, _, r, _ in tools if r)
mcps = sorted(m for _, _, _, m in tools if m)
if routers:
    print("  router_ms: n=%d p50=%d max=%d" % (len(routers), routers[len(routers) // 2], routers[-1]))
if mcps:
    print("  mcp_ms: n=%d p50=%d max=%d" % (len(mcps), mcps[len(mcps) // 2], mcps[-1]))
print("GLM TURNS:", len(glm))
print("SMALLTALK TURNS:", len(smalltalk))
