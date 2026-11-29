"""One-adapter two-corpus candidate test on the isolated 8012 instance
(both corpora already loaded in pilot.db). Alternation + mixed batch +
isolation checks + unknown collection + cross-corpus abstention."""
import json, time, uuid, urllib.request, concurrent.futures as cf
sys_path = "/opt/data/projects/me3/docs/me4-eval"
import sys; sys.path.insert(0, sys_path)
from answer_battery import run_answer

OUT="/home/aldlinux/.local/share/me4-lightrag/eval-20261129"
CASES=[("a01-title","ai221-enriched","Based on the report, what is the title of the paper?"),
       ("f06-tamarind-arrival","voice_model_comparison","What time does the Tamarind ferry arrive?"),
       ("a10-physics-eq","ai221-enriched","What is the physics baseline equation in the report?"),
       ("f02-cheapest","voice_model_comparison","Which ferry is the cheapest?"),
       ("a20-fig2","ai221-enriched","What does Figure 2 on page 8 show?"),
       ("f03-acacia-cancelled","voice_model_comparison","Is the Acacia ferry cancelled?")]
out=[]
# 1) alternation
for label, coll, q in CASES:
    r=run_answer(coll,q,f"alt-{label}"); r["phase"]="alternation"
    out.append(r); print(f"{label}: cited={r.get('cited')} ans={str(r.get('answer'))[:60]}", flush=True)
    time.sleep(0.5)
# 2) mixed batch concurrent
with cf.ThreadPoolExecutor(6) as ex:
    futs={ex.submit(run_answer,c,q,f"batch-{l}"): (l,c,q) for l,c,q in CASES}
    for f,(l,c,q) in futs.items():
        r=f.result(); r["phase"]="mixed-batch"
        out.append(r); print(f"batch {l}: cited={r.get('cited')} total={r.get('total_s')}", flush=True)
# 3) isolation probes
r=run_answer("nonexistent-collection","What time does the Tamarind ferry arrive?","probe-unknown-collection")
r["phase"]="probe"; out.append(r); print("unknown-collection:", r.get("answer")[:60], r.get("error"), flush=True)
r=run_answer("voice_model_comparison","What is the physics baseline equation in the report?","probe-cross-corpus")
r["phase"]="probe"; out.append(r); print("cross-corpus (ferry db, ai221 q):", r.get("answer")[:60], "cited=",r.get("cited"), flush=True)
json.dump(out, open(f"{OUT}/one-adapter.json","w"), indent=1, ensure_ascii=False)
print("saved")
