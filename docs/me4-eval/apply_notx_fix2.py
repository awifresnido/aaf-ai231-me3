import base64, subprocess

K = "/opt/data/home/.ssh/id_ed25519"
KH = "/opt/data/.ssh/known_hosts"

def ssh_pi(cmd, timeout=60):
    return subprocess.run(["ssh", "-i", K, "-o", "IdentitiesOnly=yes",
        "-o", "UserKnownHostsFile=" + KH, "aldwinrpi4@192.168.5.12", cmd],
        capture_output=True, text=True, timeout=timeout)

BOT_PATCH = r'''
import ast

src = open("/home/aldwinrpi4/voice-agent/bot.py").read()

anchor = """                        try:
                            await conn._websocket.close()
                        except Exception as e:
                            logger.warning("STT watchdog close failed: {}", e)

            async def _on_message(self, message):"""
inject = """                        try:
                            await conn._websocket.close()
                        except Exception as e:
                            logger.warning("STT watchdog close failed: {}", e)

            def force_reconnect(self):
                \"\"\"Public reconnect hook: called by the backchannel when a turn
                has loud VAD audio but zero STT frames (silent stream drop).\"\"\"
                logger.error("STT force_reconnect: closing websocket (no-frames fix)")
                conn = self._connection
                if conn is not None:
                    self._last_msg_ts = _time.monotonic()
                    import asyncio as _aio2
                    _aio2.get_running_loop().create_task(self._safe_close(conn))

            async def _safe_close(self, conn):
                try:
                    await conn._websocket.close()
                except Exception as e:
                    logger.warning("force_reconnect close failed: {}", e)

            async def _on_message(self, message):"""
assert src.count(anchor) == 1, "anchor missing: %d" % src.count(anchor)
src = src.replace(anchor, inject)

anchor2 = """            bc_processor = BackchannelProcessor(
                timing_observer=timing, output_transport=transport.output(), tts_service=tts)
            logger.info("Backchannel processor enabled")"""
inject2 = """            bc_processor = BackchannelProcessor(
                timing_observer=timing, output_transport=transport.output(), tts_service=tts)
            if hasattr(stt, "force_reconnect"):
                bc_processor.stt_service = stt
                logger.info("Backchannel STT reconnect hook wired")
            logger.info("Backchannel processor enabled")"""
assert src.count(anchor2) == 1, "anchor2 missing: %d" % src.count(anchor2)
src = src.replace(anchor2, inject2)

open("/home/aldwinrpi4/voice-agent/bot.py", "w").write(src)
ast.parse(src)
print("bot.py patch applied + syntax OK")
'''

b64 = base64.b64encode(BOT_PATCH.encode()).decode()
r = ssh_pi("echo " + b64 + " | base64 -d | python3 -")
print(r.stdout.strip(), r.stderr.strip()[:400])
