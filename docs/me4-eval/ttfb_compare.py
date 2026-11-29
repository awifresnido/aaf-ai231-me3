import subprocess, statistics as st

def ttfb(day):
    cmd = ["ssh", "-i", "/opt/data/home/.ssh/id_ed25519", "-o", "IdentitiesOnly=yes",
           "-o", "UserKnownHostsFile=/opt/data/.ssh/known_hosts", "aldwinrpi4@192.168.5.12",
           f"grep -a '{day}' ~/voice-agent/me3-local-audio.log | grep -aE 'TTFB' | grep -aE 'DeepgramSTT' | grep -oE 'TTFB: [0-9.]+' | cut -d' ' -f2"]
    r = subprocess.run(cmd, capture_output=True, text=True).stdout.split()
    vals = [float(v) for v in r]
    if not vals:
        return f"no data"
    vals.sort()
    return f"n={len(vals)} p50={vals[len(vals)//2]} p90={vals[int(len(vals)*0.9)]} max={vals[-1]}"

print("Nov 14 Deepgram TTFB:", ttfb("2026-11-14"))
print("Nov 29 Deepgram TTFB:", ttfb("2026-11-29"))
