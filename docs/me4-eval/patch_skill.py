import subprocess

K = "/opt/data/home/.ssh/id_ed25519"
KH = "/opt/data/.ssh/known_hosts"

def ssh_pi(cmd):
    return subprocess.run(["ssh", "-i", K, "-o", "IdentitiesOnly=yes",
        "-o", "UserKnownHostsFile=" + KH, "aldwinrpi4@192.168.5.12", cmd],
        capture_output=True, text=True)

PATCH = r'''
import json

path = "/home/aldlinux/.hermes/skills/mlops/pipecat-voice-agent/SKILL.md"
# Wait - the skill lives on the ThinkPad, not the Pi. Abort this approach.
# We need to apply the patch from the ThinkPad side, not the Pi.
print("SKILL.md is on the ThinkPad, not the Pi. Aborting.")
'''

print("correct approach: patch from ThinkPad via the repo file path")
print("/opt/data/skills/mlops/pipecat-voice-agent/SKILL.md")
