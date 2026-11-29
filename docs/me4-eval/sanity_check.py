import json, subprocess

K = "/opt/data/home/.ssh/id_ed25519"
KH = "/opt/data/.ssh/known_hosts"

cmd = "grep -c 'silent drop' /home/aldwinrpi4/voice-agent/backchannel.py"
r = subprocess.run(["ssh", "-i", K, "-o", "IdentitiesOnly=yes", "-o", "UserKnownHostsFile=" + KH,
    "aldwinrpi4@192.168.5.12", cmd], capture_output=True, text=True)
print("sanity - fix still deployed on Pi:", r.stdout.strip())
