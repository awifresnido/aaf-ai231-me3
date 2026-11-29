import subprocess

out = subprocess.run(["ssh", "-i", "/opt/data/home/.ssh/id_ed25519", "-o", "IdentitiesOnly=yes",
    "-o", "UserKnownHostsFile=/opt/data/.ssh/known_hosts", "aldwinrpi4@192.168.5.12",
    "grep -a '5bc1876521' ~/voice-agent/me3-local-audio.log | grep -aE 'stt_reconnect_forced|force_reconnect|Connecting to Deepgram' | tail -8 | cut -c1-130"],
    capture_output=True, text=True).stdout
print(out)
