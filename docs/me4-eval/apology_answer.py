import json, subprocess

def ssh_pi(cmd):
    return subprocess.run(["ssh", "-i", "/opt/data/home/.ssh/id_ed25519", "-o", "IdentitiesOnly=yes",
        "-o", "UserKnownHostsFile=/opt/data/.ssh/known_hosts", "aldwinrpi4@192.168.5.12", cmd],
        capture_output=True, text=True)

cmd = "grep -a '_synthesize_text' ~/voice-agent/me3-local-audio.log | grep -a '2026-11-29 15:3'"
out = ssh_pi(cmd).stdout

events = []
for line in out.splitlines():
    m_ts = line[:23]
    m_text = None
    if "Generating TTS [" in line:
        start = line.find("Generating TTS [") + len("Generating TTS [")
        end = line.find("]", start)
        m_text = line[start:end]
    if m_text is not None:
        events.append((line[:23], m_text))

apologizing = False
for ts, text in events:
    if "catch" in text and "repeat" in text:
        print(ts, "APOLOGY:", text[:55])
        apologizing = True
    elif apologizing:
        print(ts, "  THEN-ANSWER:", text[:70])
        apologizing = False
