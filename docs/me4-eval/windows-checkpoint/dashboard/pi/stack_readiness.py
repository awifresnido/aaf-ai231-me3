"""Startup checks for the deployed Pi report and voice stack."""
import asyncio
import json
import os

import httpx

STARTING_GREETING = "Hi Aldwin! I'm Fonsi, your personal voice assistant. Say something and I will answer."
READY_GREETING = "Report search, tasks, and memory are ready."
MAX_RETRIES = 3


def failure_announcement(blockers):
    spoken_names = {"cited visual RAG answer": "a cited answer from report search"}
    names = [spoken_names.get(blocker, blocker) for blocker in blockers]
    return "I stopped the startup checks after three retries. These checks failed: " + ", ".join(names) + "."


async def http_ready(client, url):
    response = await client.get(url)
    response.raise_for_status()


async def probe_rag(client, port, collection):
    payload = {
        "mode": "e2e",
        "collection": collection,
        "question": "In Figure 1 of the report, which labeled section do the two SO2 sources feed into?",
    }
    async with asyncio.timeout(22), client.stream(
        "POST", f"http://127.0.0.1:{port}/answer", json=payload, timeout=20
    ) as response:
        response.raise_for_status()
        if collection == "ai221-enriched" and response.headers.get("X-ME4-Visual-Pages") != "1":
            raise ValueError("Visual evidence was not attached")
        answer = False
        async for line in response.aiter_lines():
            if not line.startswith("data: "):
                continue
            event = json.loads(line[6:])
            if event.get("delta", "").strip():
                answer = True
            if event.get("done") and answer and event.get("cited"):
                if collection != "ai221-enriched" or "report-05" in event["cited"]:
                    return
        raise ValueError("No complete cited RAG answer")


async def probe_tasks(client, port):
    response = await client.get(f"http://127.0.0.1:{port}/jobs")
    response.raise_for_status()
    result = response.json()
    if not isinstance(result.get("jobs"), list) or "active_job" not in result:
        raise ValueError("Saved task listing is unavailable")


async def wait_for_stack(output_ready, input_ready, memory_ready, announce, report, delay=4):
    """Report readiness or announce the failed checks after three retries."""
    rag_port = os.getenv("ME4_VOICE_ADAPTER_PORT", "8012")
    job_port = os.getenv("ME4_VOICE_JOB_PORT", "8017")
    collection = os.getenv("ME4_VOICE_COLLECTION", "ai221-enriched")
    tts = os.getenv("DGX_TTS_BASE", "http://127.0.0.1:18002").rstrip("/")
    whisper = os.getenv("DASHBOARD_ASR_URL", "http://192.168.5.11:8090/inference").rsplit("/", 1)[0]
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
                "RAG adapter": http_ready(client, f"http://127.0.0.1:{rag_port}/health"),
                "RAG model proxy": http_ready(client, "http://127.0.0.1:8790/health"),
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
                    await probe_rag(client, rag_port, collection)
                except (httpx.HTTPError, TimeoutError, ValueError):
                    blockers.append("cited visual RAG answer")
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
