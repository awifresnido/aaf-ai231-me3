import subprocess

out = subprocess.run(["ssh", "-i", "/opt/data/home/.ssh/id_ed25519", "-o", "IdentitiesOnly=yes",
    "-o", "UserKnownHostsFile=/opt/data/.ssh/known_hosts", "aldwinrpi4@192.168.5.12",
    "grep -a _synthesize_text ~/voice-agent/me3-local-audio.log | grep -a 9b4528e873 | wc -l"],
    capture_output=True, text=True).stdout
print("synthesize lines found on remote:", out.strip())
