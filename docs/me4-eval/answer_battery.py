"""Typed /answer battery against the isolated ME4 adapter (8012 via tunnel)."""
import json, time, uuid, urllib.request, sys

ADAPTER = "http://127.0.0.1:18012"
OUTDIR = "/home/aldlinux/.local/share/me4-lightrag/eval-20261129"

CASES = json.load(open("/opt/data/projects/me3/docs/me4-eval/manifest-frozen-20261129.json"))

def run_answer(collection, question, label):
    trace = uuid.uuid4().hex
    payload = {"mode": "e2e", "collection": collection, "question": question}
    req = urllib.request.Request(f"{ADAPTER}/answer", json.dumps(payload).encode(),
        {"Content-Type": "application/json", "X-ME4-Trace-ID": trace, "X-ME4-Test-Label": label})
    t0 = time.time()
    deltas, headers = [], None
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            headers = {k: r.headers.get(k) for k in ("X-ME4-BM25-Ms","X-ME4-Artifact-Ms","X-ME4-First-Delta-Ms","X-ME4-Complete-Ms")}
            first_delta = None
            for line in r:
                line = line.decode().strip()
                if not line.startswith("data:"): continue
                d = line[5:].strip()
                if d == "[DONE]": break
                ev = json.loads(d)
                if ev.get("delta"):
                    if first_delta is None: first_delta = time.time() - t0
                    deltas.append(ev["delta"])
                if ev.get("done"):
                    return {"label": label, "trace": trace, "question": question, "collection": collection,
                            "answer": "".join(deltas), "cited": ev.get("cited", []),
                            "ttft_s": round(first_delta,3) if first_delta else None,
                            "total_s": round(time.time()-t0,3), "headers": headers, "error": None}
    except Exception as e:
        return {"label": label, "trace": trace, "question": question, "collection": collection,
                "answer": "", "cited": [], "ttft_s": None, "total_s": round(time.time()-t0,3),
                "headers": headers, "error": f"{type(e).__name__}: {e}"}
    return {"label": label, "trace": trace, "question": question, "collection": collection,
            "answer": "".join(deltas), "cited": None, "ttft_s": None, "total_s": round(time.time()-t0,3),
            "headers": headers, "error": "no done frame"}

out = []
speech = len(sys.argv) > 1 and sys.argv[1] == "speech"
for c in CASES:
    if speech != bool(c.get("asr_variant")):
        continue
    q = c.get("asr_variant") if speech else c["question"]
    row = run_answer(c["corpus"], q, c["id"])
    row["expected"] = c["expected"]; row["gold"] = c["gold"]; row["type"] = c["type"]
    out.append(row)
    print(json.dumps(row, ensure_ascii=False)[:400], flush=True)

tag = "speech" if speech else "typed"
with open(f"{OUTDIR}/answers-{tag}.json", "w") as f:
    json.dump(out, f, indent=1, ensure_ascii=False)
print(f"saved {len(out)} rows")
