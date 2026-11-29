"""Gold-context and fixed-page-image controls for failed typed cases."""
import json, time, uuid, base64, urllib.request

ADAPTER = "http://127.0.0.1:18012"
OUT = "/home/aldlinux/.local/share/me4-lightrag/eval-20261129"

def stream_answer(req_body, label, headers_extra=None):
    trace = uuid.uuid4().hex
    h = {"Content-Type": "application/json", "X-ME4-Trace-ID": trace, "X-ME4-Test-Label": label}
    if headers_extra: h.update(headers_extra)
    req = urllib.request.Request(f"{ADAPTER}/answer", json.dumps(req_body).encode(), h)
    t0=time.time(); deltas=[]; first=None
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            hdr={k:r.headers.get(k) for k in ("X-ME4-BM25-Ms","X-ME4-Artifact-Ms","X-ME4-First-Delta-Ms","X-ME4-Complete-Ms")}
            for line in r:
                line=line.decode().strip()
                if not line.startswith("data:"): continue
                d=line[5:].strip()
                if d=="[DONE]": break
                ev=json.loads(d)
                if ev.get("delta"):
                    if first is None: first=time.time()-t0
                    deltas.append(ev["delta"])
                if ev.get("done"):
                    return {"label":label,"trace":trace,"answer":"".join(deltas),"cited":ev.get("cited",[]),
                            "ttft_s":round(first,3) if first else None,"total_s":round(time.time()-t0,3),"headers":hdr,"error":None}
    except Exception as e:
        return {"label":label,"trace":trace,"answer":"","cited":[],"error":f"{type(e).__name__}: {e}"}
    return {"label":label,"trace":trace,"answer":"".join(deltas),"cited":None,"error":"no done frame"}

def page_markdown(collection, page_id, db="/home/aldwinrpi4/me4-ai221-pilot.qn5sot/pilot.db"):
    import subprocess
    out=subprocess.run(["ssh","-i","/opt/data/home/.ssh/id_ed25519","-o","IdentitiesOnly=yes",
        "-o","UserKnownHostsFile=/opt/data/.ssh/known_hosts","aldwinrpi4@192.168.5.12",
        f"python3 -c \"import sqlite3,json;c=sqlite3.connect('{db}');r=c.execute('SELECT markdown FROM document_pages WHERE collection=? AND page_id=?',('{collection}','{page_id}')).fetchone();print(r[0] if r else '')\""],
        capture_output=True,text=True).stdout
    return out

out=[]
# gold controls for the typed failures
gold_cases = [
    ("a05-gold", "voice_model_comparison" if False else "ai221-enriched", "Which page is the title on?", ["report-01"]),
    ("a10-gold", "ai221-enriched", "What is the physics baseline equation in the report?", ["report-08"]),
    ("a20-gold", "ai221-enriched", "What does Figure 2 on page 8 show?", ["report-08"]),
]
for label, coll, q, pages in gold_cases:
    ctx=[]
    for p in pages:
        md=page_markdown(coll,p)
        ctx.append({"page_id":p,"markdown":md[:6000]})
    r=stream_answer({"mode":"gold","collection":coll,"question":q,"context":ctx},label)
    r["gold"]=pages
    out.append(r); print(json.dumps(r,ensure_ascii=False)[:300], flush=True)

# image-dependent: a20 fig2 via e2e with vision (adapter attaches automatically) already failed;
# try fixed-page image gold control: gold mode does not attach images (mode e2e only), so instead
# note the adapter attaches images only from top-2 retrieved pages in e2e. Record that limitation.
json.dump(out, open(f"{OUT}/gold-controls.json","w"), indent=1, ensure_ascii=False)
print("saved")
