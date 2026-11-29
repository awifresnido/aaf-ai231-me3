import json, subprocess

def fetch(day):
    cmd = f"grep -a '{day}' ~/voice-agent/me3-local-audio.log | grep -a TURN_TIMING"
    out = subprocess.run(["ssh", "-i", "/opt/data/home/.ssh/id_ed25519", "-o", "IdentitiesOnly=yes",
        "-o", "UserKnownHostsFile=/opt/data/.ssh/known_hosts", "aldwinrpi4@192.168.5.12", cmd],
        capture_output=True, text=True).stdout
    by_turn = {}
    for line in out.splitlines():
        i = line.find("{")
        try:
            e = json.loads(line[i:])
        except Exception:
            continue
        key = (e.get("run"), e.get("turn"))
        by_turn.setdefault(key, {})[e.get("event")] = e.get("at")
    gaps = []
    for key, d in by_turn.items():
        if "classifier_result" in d and "route_tool" in d:
            gaps.append((d["route_tool"] - d["classifier_result"]) * 1000)
    gaps.sort()
    n = len(gaps)
    if n:
        fast = [g for g in gaps if g < 500]
        print(f"{day}: classifier->route_tool gap: n={n}, under-500ms={len(fast)} ({len(fast)*100//n}%), p50={gaps[n//2]:.0f}ms p90={gaps[int(n*0.9)]:.0f}ms")
    else:
        print(f"{day}: no pairs")

for day in ("2026-11-14", "2026-11-28", "2026-11-29"):
    fetch(day)
