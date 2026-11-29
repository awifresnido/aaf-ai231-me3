import subprocess

cmd = "grep -a 'Connecting to Deepgram' ~/voice-agent/me3-local-audio.log | grep -a '2026-11-29 1[45]' | tail -5"
out = subprocess.run(["ssh", "-i", "/opt/data/home/.ssh/id_ed25519", "-o", "IdentitiesOnly=yes",
    "-o", "UserKnownHostsFile=/opt/data/.ssh/known_hosts", "aldwinrpi4@192.168.5.12", cmd],
    capture_output=True, text=True).stdout
print("Deepgram connects today 14:xx-15:xx:")
print(out)
