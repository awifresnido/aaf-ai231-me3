import json, urllib.request, time

COLLECTION = "f48df1f473224fcf9e008e2afe3b8958"

def ask(q, web=False, label=""):
    t0 = time.time()
    req = urllib.request.Request("http://127.0.0.1:8014/ask",
        json.dumps({"collection": COLLECTION, "question": q, "web": web}).encode(),
        {"Content-Type": "application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=120))
    print(f"{label}: route={r.get('route')} t={time.time()-t0:.1f}s")
    print("  ans:", str(r.get("answer"))[:140].replace("\n", " "))
    print("  cited:", r.get("cited"), "web:", len(r.get("web_sources") or []))

ask("Based on the report, what is the title of the paper?", False, "title")
ask("What is the physics baseline equation in the report?", False, "physics")
ask("Which ferry is the cheapest?", False, "ferry-cheapest")
ask("What does Figure 2 on page 8 show?", False, "fig2")
ask("Which ferry departs at 6:10 PM and how much is it?", False, "ferry-row")
ask("What are the limitations of the study?", False, "limitations")
