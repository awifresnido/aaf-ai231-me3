import base64, json, subprocess

K = "/opt/data/home/.ssh/id_ed25519"
KH = "/opt/data/.ssh/known_hosts"

def ssh_pi(cmd, timeout=60):
    return subprocess.run(["ssh", "-i", K, "-o", "IdentitiesOnly=yes",
        "-o", "UserKnownHostsFile=" + KH, "aldwinrpi4@192.168.5.12", cmd],
        capture_output=True, text=True, timeout=timeout)

# Backup
r = ssh_pi("cp ~/voice-agent/backchannel.py ~/voice-agent/backchannel.py.bak-20261129-notx && echo backed-up")
print(r.stdout.strip())

# Patch script (runs on the Pi) — base64 it to survive quoting
PATCH = r'''
import os

src = open("/home/aldwinrpi4/voice-agent/backchannel.py").read()

# 1. add stt_service attr + reconnect plumbing in __init__
anchor = "        self.clips = _load_clips(clip_dir) if self.enabled else {}"
inject = ("        self.stt_service = None          # set by bot.py: ResilientDeepgramSTT for force_reconnect\n"
          "        self._no_tx_streak = 0           # consecutive loud turns with zero STT frames\n"
          "        self._no_tx_threshold = int(os.getenv(\"STT_RECONNECT_NO_TX\", \"1\"))")
assert src.count(anchor) == 1, "anchor missing"
src = src.replace(anchor, anchor + "\n" + inject)

# 2. in _fire_no_transcript, extend the apology block with reconnect logic
tts_block = ("        if self.tts is not None:\n"
             "            await self.tts.queue_frame(TTSSpeakFrame(\n"
             "                text=\"I didn't catch that. Could you please repeat it?\"))\n"
             "        else:\n"
             "            logger.error(\"No-transcript bail but no TTS service is available\")")
assert tts_block in src, "tts block missing"
reconnect_block = tts_block + """

        # Deepgram silent-drop fix: a loud turn with zero STT frames means the
        # stream is dead even if keepalives flow. Force a reconnect after
        # STT_RECONNECT_NO_TX consecutive such turns (default 1).
        if (self._turn_audio_rms_max > 1000
                and self._turn_transcription_frames == 0
                and self._turn_interim_frames == 0):
            self._no_tx_streak += 1
            if (self._no_tx_streak >= self._no_tx_threshold
                    and self.stt_service is not None
                    and hasattr(self.stt_service, "force_reconnect")):
                self.record("stt_reconnect_forced", streak=self._no_tx_streak)
                self._no_tx_streak = 0
                try:
                    self.stt_service.force_reconnect()
                except Exception as exc:
                    logger.error("STT reconnect failed: {}", type(exc).__name__)
        else:
            self._no_tx_streak = 0"""
src = src.replace(tts_block, reconnect_block)

open("/home/aldwinrpi4/voice-agent/backchannel.py", "w").write(src)
print("patch applied")
'''

b64 = base64.b64encode(PATCH.encode()).decode()
r = ssh_pi("echo " + b64 + " | base64 -d | python3 && python3 -c \"import ast; ast.parse(open('/home/aldwinrpi4/voice-agent/backchannel.py').read()); print('syntax OK')\"")
print(r.stdout.strip(), r.stderr.strip()[:300])
