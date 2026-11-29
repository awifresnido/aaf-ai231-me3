"""Latency repeat subset: warm repeats of a fixed subset, cold-after-idle single shots."""
import json, time, uuid, urllib.request, statistics as st, sys
sys.path.insert(0, "/opt/data/projects/me3/docs/me4-eval")
from answer_battery import run_answer  # reuses ADAPTER + trace plumbing

SUBSET = [
    ("a03-pagecount", "ai221-enriched", "How many pages does the report have?"),
    ("a10-physics-eq", "ai221-enriched", "What is the physics baseline equation in the report?"),
    ("a12-operational-mask", "ai221-enriched", "What conditions define the operational mask in the study?"),
    ("f06-tamarind-arrival", "voice_model_comparison", "What time does the Tamarind ferry arrive?"),
    ("f02-cheapest", "voice_model_comparison", "Which ferry is the cheapest?"),
]
out=[]
# warm: 3 repeats each
for label, coll, q in SUBSET:
    for i in range(3):
        r = run_answer(coll, q, f"{label}-warm{i}")
        r["repeat"]=i; r["phase"]="warm"
        out.append(r); print(f"{label} warm{i}: ttft={r.get('ttft_s')} total={r.get('total_s')}", flush=True)
        time.sleep(1)
# cold: idle 70s then one shot each (only 2 cases to bound time)
for label, coll, q in [SUBSET[1], SUBSET[3]]:
    time.sleep(70)
    r = run_answer(coll, q, f"{label}-cold")
    r["phase"]="cold"
    out.append(r); print(f"{label} COLD: ttft={r.get('ttft_s')} total={r.get('total_s')}", flush=True)
json.dump(out, open("/home/aldlinux/.local/share/me4-lightrag/eval-20261129/latency-repeat.json","w"), indent=1)
print("saved")
