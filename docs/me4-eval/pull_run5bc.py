import json, subprocess

# pull the actual TURN_TIMING events for run 5bc1876521 via ssh, process locally
cmd = "grep -a '5bc1876521' ~/voice-agent/me3-local-audio.log | grep -a TURN_TIMING"
out = subprocess.run(["ssh", "-i", "/opt/data/home/.ssh/id_ed25519", "-o", "IdentitiesOnly=yes",
    "-o", "UserKnownHostsFile=/opt/data/.ssh/known_hosts", "aldwinrpi4@192.168.5.12", cmd],
    capture_output=True, text=True).stdout

with open("/opt/data/projects/me3/docs/me4-eval/run5bc.jsonl", "w") as f:
    f.write(out)
print("events written:", len(out.splitlines()))
