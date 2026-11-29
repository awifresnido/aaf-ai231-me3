import json, subprocess

K = "/opt/data/home/.ssh/id_ed25519"
KH = "/opt/data/.ssh/known_hosts"

def ssh_pi(cmd):
    return subprocess.run(["ssh", "-i", K, "-o", "IdentitiesOnly=yes",
        "-o", "UserKnownHostsFile=" + KH, "aldwinrpi4@192.168.5.12", cmd],
        capture_output=True, text=True)

# Verify the deployed patch is live and syntactically valid on the Pi
checks = {
    "backchannel syntax": "python3 -c \"import ast; ast.parse(open('/home/aldwinrpi4/voice-agent/backchannel.py').read()); print('ok')\"",
    "bot syntax": "python3 -c \"import ast; ast.parse(open('/home/aldwinrpi4/voice-agent/bot.py').read()); print('ok')\"",
    "stt_service wired in code": "grep -c 'stt_service = stt' /home/aldwinrpi4/voice-agent/bot.py",
    "reconnect hook exists": "grep -c 'def force_reconnect' /home/aldwinrpi4/voice-agent/bot.py",
    "no_tx streak logic exists": "grep -c '_no_tx_streak' /home/aldwinrpi4/voice-agent/backchannel.py",
    "service active": "systemctl --user is-active me3-local-audio.service",
}
for name, cmd in checks.items():
    r = ssh_pi(cmd)
    print(f"{name}: {r.stdout.strip() or r.stderr.strip()[:100]}")
