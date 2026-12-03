"""Same-origin dashboard endpoints for jobs and manually submitted voice turns."""
import asyncio
import io
import wave
import json
import re
import os
from pathlib import Path
import subprocess
from contextlib import suppress
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api")
MAX_AUDIO_BYTES = 12 * 1024 * 1024


def require_same_origin(request):
    if request.headers.get("origin") != str(request.base_url).rstrip("/"):
        raise HTTPException(403, "Open the dashboard directly to send a message.")


async def voice_worker(action, **fields):
    path = Path(os.environ.get("DASHBOARD_VOICE_SOCKET", f"/run/user/{os.getuid()}/me3-dashboard-voice.sock"))
    try:
        async with asyncio.timeout(5):
            reader, writer = await asyncio.open_unix_connection(path, limit=8 * 1024 * 1024)
            try:
                writer.write(json.dumps(dict(action=action, **fields)).encode() + b"\n")
                await writer.drain()
                result = json.loads(await reader.readline())
            finally:
                writer.close()
                await writer.wait_closed()
    except (OSError, TimeoutError, ValueError) as exc:
        raise HTTPException(503, "Live voice worker is unavailable.") from exc
    if result.get("error"):
        raise HTTPException(422, result["error"])
    return result


@router.get("/conversation")
async def conversation(request: Request):
    if request.headers.get("origin") is not None:
        require_same_origin(request)
    return await voice_worker("snapshot")


@router.get("/report-jobs")
async def report_jobs(request: Request):
    if request.headers.get("origin") is not None:
        require_same_origin(request)
    base = os.environ.get("DASHBOARD_JOBS_URL", "http://127.0.0.1:8017")
    try:
        async with httpx.AsyncClient(timeout=4, trust_env=False) as client:
            response = await client.get(base.rstrip("/") + "/jobs")
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise HTTPException(503, "Report tasks are unavailable.") from exc


@router.get("/report-jobs/{job}/preview")
async def report_job_preview(request: Request, job: str):
    if request.headers.get("origin") is not None:
        require_same_origin(request)
    if not re.fullmatch(r"[a-f0-9]{32}", job):
        raise HTTPException(404, "Unknown task.")
    base = os.environ.get("DASHBOARD_JOBS_URL", "http://127.0.0.1:8017").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
            preview = await client.get(f"{base}/jobs/{job}/preview")
            if preview.status_code == 404:
                raise HTTPException(404, "This task has no verified preview.")
            location = preview.headers.get("location", "")
            if preview.status_code != 303 or not re.fullmatch(
                    rf"/jobs/{job}/artifacts/[0-9]+-[a-f0-9]{{16}}/index\.html", location):
                raise HTTPException(502, "Invalid task preview response.")
            artifact = await client.get(base + location)
            artifact.raise_for_status()
    except httpx.HTTPError as exc:
        raise HTTPException(503, "Task preview is unavailable.") from exc
    return Response(artifact.content, media_type="text/html", headers={
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
    })


class CorpusSelection(BaseModel):
    corpus: str | None


@router.get("/corpora")
async def list_corpora(request: Request):
    if request.headers.get("origin") is not None:
        require_same_origin(request)
    return await corpus_request()


@router.post("/corpora/selection")
async def select_corpus(request: Request, selection: CorpusSelection):
    require_same_origin(request)
    return await corpus_request(selection)


async def corpus_request(selection=None):
    base = os.environ.get("DASHBOARD_JOBS_URL", "http://127.0.0.1:8017").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=8 if selection is not None else 4, trust_env=False) as client:
            if selection is None:
                response = await client.get(base + "/corpora")
            else:
                response = await client.post(base + "/corpora/selection", json={"corpus": selection.corpus})
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(503, "Corpus service unavailable.") from exc


class JobSelection(BaseModel):
    job: str = Field(pattern=r"^[a-f0-9]{32}$")


@router.post("/report-jobs/selection")
async def select_job(request: Request, selection: JobSelection):
    require_same_origin(request)
    base = os.environ.get("DASHBOARD_JOBS_URL", "http://127.0.0.1:8017")
    try:
        async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
            response = await client.post(base.rstrip("/") + "/jobs/voice/selection",
                                         json={"job": selection.job})
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(503, "Could not switch tasks.") from exc


class TaskTitle(BaseModel):
    title: str = Field(min_length=1, max_length=140)


class CorpusTitle(TaskTitle):
    corpus: str = Field(pattern=r"^[a-z0-9_-]{1,80}$")


@router.post("/corpora/rename")
async def rename_corpus(request: Request, update: CorpusTitle):
    require_same_origin(request)
    return await change_saved_item("/corpora/rename",
                                   {"corpus": update.corpus, "title": update.title},
                                   "Could not rename the corpus.")


@router.post("/report-jobs/{job}/delete")
async def delete_job(request: Request, job: str):
    require_same_origin(request)
    if not re.fullmatch(r"[a-f0-9]{32}", job):
        raise HTTPException(404, "Unknown task.")
    return await change_saved_item(f"/jobs/{job}/delete", {}, "Could not delete the task.")


async def change_saved_item(path, payload, error):
    base = os.environ.get("DASHBOARD_JOBS_URL", "http://127.0.0.1:8017").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=12, trust_env=False) as client:
            response = await client.post(base + path, json=payload)
            result = response.json()
            if response.status_code in {400, 404}:
                raise HTTPException(response.status_code, result.get("error") or error)
            response.raise_for_status()
            return result
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(503, error) from exc


@router.post("/report-jobs/{job}/rename")
async def rename_job(request: Request, job: str, update: TaskTitle):
    require_same_origin(request)
    if not re.fullmatch(r"[a-f0-9]{32}", job) or not update.title.strip():
        raise HTTPException(422, "Enter a task name of up to 140 characters.")
    base = os.environ.get("DASHBOARD_JOBS_URL", "http://127.0.0.1:8017")
    try:
        async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
            response = await client.post(base.rstrip("/") + f"/jobs/{job}/rename", json={"title": update.title})
            response.raise_for_status()
            return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(503, "Could not rename the task.") from exc


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=12000)


@router.post("/conversation/message", status_code=202)
async def send_message(request: Request, message: Message):
    require_same_origin(request)
    return await voice_worker("submit", text=message.text)


def convert_audio(audio):
    pcm = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "matroska",
         "-i", "pipe:0", "-vn", "-ac", "1", "-ar", "16000", "-t", "300",
         "-c:a", "pcm_s16le", "-f", "s16le", "pipe:1"],
        input=audio, capture_output=True, check=True, timeout=12,
    ).stdout
    if not pcm:
        raise ValueError("Empty microphone recording")
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        wav.writeframes(pcm)
    return output.getvalue()


class RecordingCommand(BaseModel):
    command: Literal["begin", "renew", "release"]
    token: str | None = Field(default=None, pattern=r"^[a-f0-9]{32}$")


@router.post("/conversation/recording")
async def recording(request: Request, message: RecordingCommand):
    require_same_origin(request)
    if message.command != "begin" and not message.token:
        raise HTTPException(422, "A Speak recording token is required.")
    return await voice_worker("recording", command=message.command, token=message.token)


@router.post("/conversation/audio", status_code=202)
async def send_audio(request: Request):
    require_same_origin(request)
    if request.headers.get("content-type", "").split(";")[0] != "audio/webm":
        raise HTTPException(415, "Expected a WebM microphone recording.")
    token = request.headers.get("x-recording-lease", "")
    if not re.fullmatch(r"[a-f0-9]{32}", token):
        raise HTTPException(422, "Start a Speak recording before sending audio.")
    await voice_worker("recording", command="claim", token=token)
    try:
        return await transcribe_recording(request, token)
    finally:
        with suppress(HTTPException):
            await voice_worker("recording", command="release", token=token)


async def transcribe_recording(request, token):
    audio = bytearray()
    async for chunk in request.stream():
        audio.extend(chunk)
        if len(audio) > MAX_AUDIO_BYTES:
            raise HTTPException(413, "The recording is too large.")
    try:
        wav = await asyncio.to_thread(convert_audio, audio)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise HTTPException(422, "Could not read the microphone recording.") from exc

    base = os.environ.get("DASHBOARD_ASR_URL", "http://192.168.5.11:8090/inference")
    try:
        async with httpx.AsyncClient(timeout=60, trust_env=False) as client:
            response = await client.post(
                base, files={"file": ("speech.wav", wav, "audio/wav")},
                data={"response_format": "json", "temperature": "0",
                      "language": os.environ.get("DASHBOARD_ASR_LANGUAGE", "en")},
            )
            response.raise_for_status()
            transcript = response.json()["text"].strip()
    except (httpx.HTTPError, ValueError, KeyError, AttributeError) as exc:
        raise HTTPException(502, "Speech transcription is unavailable.") from exc
    if not transcript:
        raise HTTPException(422, "No speech was recognized.")
    return await voice_worker("submit", text=transcript, token=token)
