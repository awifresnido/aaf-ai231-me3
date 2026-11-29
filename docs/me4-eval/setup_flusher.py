import json, subprocess

K = "/opt/data/home/.ssh/id_ed25519"
KH = "/opt/data/.ssh/known_hosts"

def ssh_j(cmd):
    return subprocess.run(["ssh", "-i", K, "-o", "IdentitiesOnly=yes",
        "-o", "UserKnownHostsFile=" + KH, f"aldwin@192.168.5.11", cmd],
        capture_output=True, text=True)

script = """#!/bin/bash
SRC=aldwinrpi4@192.168.5.12:/dev/shm/turn-memory/memory.db
DST=/home/aldwin/turn-memory-backup/memory.db
scp -o BatchMode=yes -o ConnectTimeout=10 -i /home/aldwin/.ssh/id_ed25519_pull "$SRC" "$DST.tmp" && mv "$DST.tmp" "$DST"
date >> /home/aldwin/turn-memory-backup/pull.log
"""

# 1. write pull script via base64 to survive quoting
import base64
b64 = base64.b64encode(script.encode()).decode()
r = ssh_j("mkdir -p ~/turn-memory-backup && echo " + b64 + " | base64 -d > ~/turn-memory-backup/pull.sh && chmod +x ~/turn-memory-backup/pull.sh && echo script-ok")
print("create:", r.stdout.strip(), r.stderr.strip())

# 2. first pull test
r = ssh_j("~/turn-memory-backup/pull.sh && ls -la ~/turn-memory-backup/")
print("pull:", r.stdout.strip(), r.stderr.strip())

# 3. systemd user timer
svc = "[Unit]\nDescription=Pull Pi turn-memory DB to NVMe\n\n[Service]\nType=oneshot\nExecStart=/home/aldwin/turn-memory-backup/pull.sh\n"
tim = "[Unit]\nDescription=Pull turn-memory every 5 min\n\n[Timer]\nOnBootSec=2min\nOnUnitActiveSec=5min\n\n[Install]\nWantedBy=timers.target\n"
r = ssh_j("mkdir -p ~/.config/systemd/user && echo " + base64.b64encode(svc.encode()).decode() +
          " | base64 -d > ~/.config/systemd/user/turn-memory-pull.service && echo " +
          base64.b64encode(tim.encode()).decode() + " | base64 -d > ~/.config/systemd/user/turn-memory-pull.timer && " +
          "systemctl --user daemon-reload && systemctl --user enable --now turn-memory-pull.timer && echo timer-armed")
print("timer:", r.stdout.strip(), r.stderr.strip())
