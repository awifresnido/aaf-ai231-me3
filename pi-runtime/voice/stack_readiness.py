"""Startup checks for the deployed Pi report and voice stack."""
import asyncio
import os

import httpx

STARTING_GREETING = "Hi DemoUser! I'm Fonsi, your personal voice assistant. Say something and I will answer."
READY_GREETING = "Report search, tasks, and memory are ready."
MAX_RETRIES = 3


def failure_announcement(blockers):
    spoken_names = {"ME4 document search": "the document search service"}
    names = [spoken_names.get(blocker, blocker) for blocker in blockers]
    return "I stopped the startup checks after three retries. These checks failed: " + ", ".join(names) + "."


async def http_ready(client, url):
    response = await client.get(url)
    response.raise_for_status()


async def probe_rag(client, port):
    await http_ready(client, f"http://127.0.0.1:{port}/health")
    response = await client.get(f"http://127.0.0.1:{port}/corpora")
    response.raise_for_status()
    if not isinstance(response.json().get("corpora"), list):
        raise ValueError("Corpus registry is unavailable")


async def probe_tasks(client, port):
    response = await client.get(f"http://127.0.0.1:{port}/jobs")
    response.raise_for_status()
    result = response.json()
    if not isinstance(result.get("jobs"), list) or "active_job" not in result:
        raise ValueError("Saved task listing is unavailable")


async def wait_for_stack(output_ready, input_ready, memory_ready, announce, report, delay=4):
    """Report readiness or announce the failed checks after three retries."""
    job_port = os.getenv("ME4_VOICE_JOB_PORT", "8017")
    rag_port = os.getenv("ME4_VOICE_ADAPTER_PORT", job_port)
    tts = os.getenv("DGX_TTS_BASE", "http://127.0.0.1:18002").rstrip("/")
    whisper = os.getenv("DASHBOARD_ASR_URL", "http://192.0.2.1:8090/inference").rsplit("/", 1)[0]
    started = False
    previous = None
    async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
        for attempt in range(MAX_RETRIES + 1):
            checks = {
                "speech output": http_ready(client, tts + "/health"),
                "Speak transcription": http_ready(client, whisper + "/"),
                "dashboard": http_ready(client, "http://127.0.0.1:9010/api/state"),
                "report website": http_ready(client, "http://127.0.0.1:8000/report/"),
                "report tasks": probe_tasks(client, job_port),
                "memory": asyncio.wait_for(memory_ready(), timeout=5),
            }
            results = await asyncio.gather(*checks.values(), return_exceptions=True)
            blockers = [name for name, result in zip(checks, results) if isinstance(result, Exception)]
            if not output_ready():
                blockers.append("speaker")
            if not input_ready():
                blockers.append("hands-free speech recognition")
            if not started and "speech output" not in blockers and "speaker" not in blockers:
                await announce(STARTING_GREETING)
                started = True
            if not blockers:
                try:
                    await probe_rag(client, rag_port)
                except (httpx.HTTPError, TimeoutError, ValueError):
                    blockers.append("ME4 document search")
            if not blockers:
                report((), "ready")
                await announce(READY_GREETING)
                return
            state = tuple(blockers)
            if attempt == MAX_RETRIES:
                report(state, "readiness_failed")
                if "speech output" not in blockers and "speaker" not in blockers:
                    await announce(failure_announcement(blockers))
                return
            if state != previous:
                report(state, "waiting")
                previous = state
            await asyncio.sleep(delay)
