import base64, subprocess

K = "/opt/data/home/.ssh/id_ed25519"
KH = "/opt/data/.ssh/known_hosts"

def push(local, remote):
    r = subprocess.run(["scp", "-q", "-i", K, "-o", "IdentitiesOnly=yes",
        "-o", "UserKnownHostsFile=" + KH, local, f"aldwinrpi4@192.168.5.12:{remote}"],
        capture_output=True, text=True)
    print(remote, "->", "OK" if r.returncode == 0 else "FAIL " + r.stderr[:100])

push("/opt/data/projects/me3/docs/me4-eval/50q_speech_script.txt", "~/ai221-eval/")
push("/opt/data/projects/me3/docs/me4-eval/50q_speech_script.sh", "~/ai221-eval/")
push("/opt/data/projects/me3/docs/me4-eval/50q_report.sh", "~/ai221-eval/")

# verify the report script runs against the most recent completed run
r = subprocess.run(["ssh", "-i", K, "-o", "IdentitiesOnly=yes", "-o", "UserKnownHostsFile=" + KH,
    "aldwinrpi4@192.168.5.12", "bash ~/ai221-eval/50q_report.sh 7ff6c07a3e 2>&1 | tail -20"],
    capture_output=True, text=True)
print(r.stdout)
