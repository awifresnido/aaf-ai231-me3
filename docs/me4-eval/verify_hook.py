import json, subprocess

K = "/opt/data/home/.ssh/id_ed25519"
KH = "/opt/data/.ssh/known_hosts"
src_path = "/home/aldwinrpi4/voice-agent/backchannel.py"

def sh(cmd):
    r = subprocess.run(["ssh", "-i", K, "-o", "IdentitiesOnly=yes",
        "-o", "UserKnownHostsFile=" + KH, "aldwinrpi4@192.168.5.12", cmd],
        capture_output=True, text=True)
    return r.stdout.strip()

out = sh("grep -n '_no_tx_streak\\|force_reconnect\\|stt_service' /home/aldwinrpi4/voice-agent/backchannel.py")
print(out)
