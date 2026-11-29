local = "/opt/data/skills/mlops/voice-agent-asr-streaming-lessons/references/battery-run-20261129.md"
src = open(local).read()
marker = "## Deployment verification commands (all on the Pi)"
first = src.find(marker)
# find the tail duplication: it starts right after the last line of the first block
# which is "- Env backups on the Pi: ... prognar."
last_backup = src.find("prognar")
end_of_clean = src.find("\n\n", last_backup) if last_backup != -1 else -1
# everything after end_of_clean that repeats the commands is duplication; the tail after
# the second-ish marker starting with "t_service = stt" is the junk
junk_start = src.find("t_service = stt\" ~/voice-agent/bot.py` — expect 1", end_of_clean)
if junk_start != -1:
    # the junk begins with a newline before "t_service..."
    junk_nl = src.rfind("\n", 0, junk_start)
    src = src[:junk_nl].rstrip() + "\n"
    open(local, "w").write(src)
    print("tail duplication removed")
else:
    print("no tail duplication found")
