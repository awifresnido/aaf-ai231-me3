"""Optional text-command bridge for the existing Pi speech pipeline."""
import asyncio
import json
import os
from contextlib import closing
from datetime import datetime
from pathlib import Path
import re
import sqlite3
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener


# Allow the service to finish a write while its SQLite lock is busy.
TASK_REQUEST_TIMEOUT = 12


SPOKEN_NUMBERS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")
NUMBER_PATTERN = r"(?:[0-9]+|" + "|".join(SPOKEN_NUMBERS) + ")"
SWITCH_PHRASE = r"(?:open|select|switch to|resume|go to)"
TASK_CORPUS = re.compile(
    r"^(?:(?:no|now|please|i said|i meant) )*(?:point|link|attach) "
    r"(.{0,140}?\b(?:task|session)\b.{0,140}?)(?: (?:to|with)(?: (.+?)(?: corpus)?)?)?$", re.I,
)


def task_number(text):
    if text in SPOKEN_NUMBERS:
        return SPOKEN_NUMBERS.index(text) + 1
    return int(text) if text.isascii() and text.isdecimal() and len(text) <= 9 else None


def normalize(text):
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def calendar_question(text):
    return bool(re.fullmatch(
        r"(?:(?:please|now) )*(?:"
        r"(?:what(?: s| is)|tell me|give me|say) (?:me )?(?:the )?(?:current )?date(?: today| now)?"
        r"|what (?:date|day) (?:is it(?: today)?|is today|are we on)"
        r"|today s date|date today|today s day)", normalize(text)))


def calendar_reply():
    now = datetime.now().astimezone()
    return f"Today is {now:%A}, {now:%B} {now.day}, {now.year}."


def corpus_status_request(plain):
    return bool(re.fullmatch(
        r"(?:what|which) corpus (?:is (?:selected|active)|are you using)(?: right now)?"
        r"|which of (?:these|the) (?:three|3|corpora) is (?:your |the )?active corpus"
        r"|(?:(?:(?:what|which)(?: s| is)?|(?:give|tell|show) me) (?:your |the )?)?"
        r"(?:current|active|selected) (?:corpus|purpose)(?: right now| rate)?", plain))


def parse(text):
    attachment = task_corpus_request(text)
    if attachment:
        return "attach_task_corpus", ""
    scoped = re.match(
        r"^\s*(?:for|in|using the (?:files|documents) (?:in|for)) "
        r"(?:this|the selected|the current) (?:task|session)\s*[,.:]?\s+(.+)$", text, re.I,
    )
    if scoped:
        return "ask_task_documents", scoped[1]
    if re.fullmatch(r"(?:what (?:was|is) my last question|what did i ask last)"
                    r"(?: (?:in|for|on) this (?:task|session))?", normalize(text)):
        return "last_task_question", ""
    draft = re.fullmatch(
        r"\s*(?:(?:can|could|would) you\s+|please\s+)?(?:create|make|add|start)\s+"
        r"(?:(?:a|another)\s+)?(?:new\s+)?(?:task|job|project|session)\s+(?:named|called)\s+"
        r"(.+?)\s*[?!.]*\s*", text, re.I,
    )
    if draft:
        return "create_draft", draft[1].strip().strip('“”"')
    rename = re.fullmatch(
        r"\s*(?:(?:can|could|would) you\s+|please\s+)?rename\s+"
        r"(?:(?:the|my|this|current|active|selected|report)\s+)*(?:task|job|session)\b"
        r"(?:\s+(?:to|as)\s+(.+?))?\s*[?!.]?\s*",
        text, re.I,
    )
    if rename:
        return "rename", (rename[1] or "").strip().strip('“”"')
    # Keep task and job phrasing compatible with saved session commands.
    plain = re.sub(r"\b(?:job|session)(s?)\b", r"task\1", normalize(text))
    plain = re.sub(r"^(?:can|could|would) you(?: please)? |^please ", "", plain)
    plain = re.sub(r"^(?:no )?i (?:said|meant) (?:please )?", "", plain)
    plain = re.sub(r" (?:right now|please)$", "", plain)
    followup = re.sub(r"^(?:(?:and|now|please) |i want you to )+", "", plain)
    if re.match(r"^(?:create|build|make) (?:me )?(?:a|the) (?:summary )?website\b", followup):
        return "build_task_website", followup
    if re.fullmatch(r"(?:i (?:specifically )?asked you to (?:create|build|make) (?:a|the) website.*|"
                    r"(?:what|where) (?:happened to|is) (?:my|the|this) website|"
                    r"what did i (?:ask|tell) you to do(?: (?:for|on) this task)?|"
                    r"(?:show|give|tell) me (?:the )?history (?:of|for) (?:this|the selected) task)", followup):
        return "context", ""
    if re.fullmatch(r"give me (?:a )?(?:running |progress )?updates? every minute"
                    r"(?: while you are (?:doing it|working))?", followup):
        return "milestone_progress", ""
    preview_text = re.sub(r" (?:to|on|via) (?:my )?telegram$", "", plain)
    preview = re.fullmatch(
        r"(?:i (?:only )?want |(?:send|show|give|get)(?: me)? |open |share |where(?: s| is) |"
        r"what(?: s| is) )?(?:(?:the|a|my) )?"
        r"(?:(?P<before>.+?) preview (?:link|url)|preview(?: (?:link|url))?|(?:link|url))"
        r"(?: (?:for|to|of) (?P<after>.+?))?", preview_text,
    )
    if preview:
        send = preview_text != plain and re.match(r"^(?:send|share)\b", preview_text)
        return ("send_preview" if send else "preview"), preview["before"] or preview["after"] or ""
    if re.fullmatch(r"(?:what|which) (?:(?:active|current|selected) )?(?:report )?task "
                    r"are you (?:currently )?(?:working on|doing|on)", plain):
        return "status", ""
    if re.fullmatch(r"(?:start|create|build)(?: a new task (?:for|to build))? (?:the |my |an? )?ai\s*222 (?:finals )?reviewer(?: task| website)?", plain):
        return "create_reviewer", ""
    if re.fullmatch(r"(?:resume|continue|switch to) (?:the |my )?ai\s*222 (?:finals )?reviewer(?: task)?", plain):
        return "resume_reviewer", ""
    if re.fullmatch(r"retry (?:the |my )?ai\s*222 (?:finals )?reviewer(?: task)?", plain):
        return "retry_reviewer", ""
    if re.fullmatch(r"rebuild (?:the |my )?ai\s*222 (?:finals )?reviewer(?: task)?", plain):
        return "rebuild_reviewer", ""
    if re.fullmatch(r"(?:give me (?:an? |some )?(?:progress )?updates?|(?:do you have (?:an? |any )?)?updates?|any updates?|how is it going|"
                    r"what(?: s| is) the (?:progress|status))(?: (?:while you are doing it|"
                    r"on (?:this task|the current task|(?:the |my )?ai\s*222 (?:finals )?reviewer)))?", plain):
        return "progress", "reviewer" if re.search(r"ai\s*222", plain) else ""
    if re.match(r"^(?:give me (?:an? |some )?(?:progress )?updates?|any updates)\b", plain):
        if re.search(r"\b(?:which slides|which decks|what are you doing|what have you done)\b", plain):
            return "progress", ""
        named = re.match(r"^(?:give me (?:an? |some )?(?:progress )?updates?|any updates) on (.+)$", plain)
        if named and not re.fullmatch(r"(?:my |the )?(?:website|memo|task)s?", named[1]):
            return "unresolved_progress", named[1]
    if plain in {"tasks", "saved tasks", "missed all tasks"} or re.fullmatch(
        r"(?:list|least|show|read|what are|what(?: s| is) on)(?: me)? (?:all (?:of )?)?"
        r"(?:(?:the|my|your|our) )?(?:recent |saved |safe |report )*tasks?"
        r"(?: (?:that )?you (?:are )?have(?: saved)?)?", plain,
    ):
        return "list", ""
    if re.fullmatch(r"how many (?:(?:saved|remaining) )?tasks? (?:do (?:i|you) have|are left|are there)"
                    r"(?: (?:left|remaining))?", plain):
        return "count", ""
    deleting = re.fullmatch(r"(?:delete|remove|archive) (?:the |my )?(.+)", plain)
    if deleting and not re.match(r"^reminders?\b", deleting[1]) and re.search(
            r"^(?:(?:this|current|active|selected) )?tasks?\b|\btasks?$", deleting[1]):
        return "delete_task", deleting[1]
    if plain in {"this task", "current task", "active task", "task status", "status of this task"} or re.fullmatch(
        r"(?:which|what) (?:report )?task is (?:currently )?(?:active|selected|open)", plain,
    ):
        return "status", ""
    if re.fullmatch(r"what(?: s| is) your (?:current|active) task|(?:check )?what task are you currently on", plain):
        return "status", ""
    if re.fullmatch(r"(?:what|which)(?: s| is)? (?:(?:the|your|my) )?(?:active|current|selected) (?:task|test)"
                    r"(?: (?:do (?:i|you) have|(?:are you|you are) (?:in|on|working on)))?", plain):
        return "status", ""
    if re.fullmatch(r"(?:what|which) (?:saved )?tasks(?: do (?:i|you) have| are (?:saved|on (?:my|your) list))", plain):
        return "list", ""
    revision = re.fullmatch(
        rf"(?:(find|show(?: me)?|which|what(?: about)?|{SWITCH_PHRASE}) )?"
        rf"(?:the |my )?(?:(?:report )?task (?:with |at |is (?:on |at )?)?)?"
        rf"revision (?:number )?({NUMBER_PATTERN})", plain,
    )
    if revision:
        switch = re.fullmatch(SWITCH_PHRASE, revision[1] or "") is not None
        return ("switch_revision" if switch else "find_revision"), revision[2]
    numbered = re.fullmatch(
        rf"(?:i meant |what about |status of )?(?:the )?task (?:number )?({NUMBER_PATTERN})",
        plain,
    )
    if numbered:
        return "number_status", numbered[1]
    if re.fullmatch(
        r"(?:which|what) (?:report )?tasks? (?:is|are) (?:currently )?running", plain,
    ):
        return "running", ""
    if plain in {"task context", "task brief", "summarize the active task", "summarize this task"} or re.fullmatch(
        r"(?:tell me about|what is the context of|what is the brief for) "
        r"(?:the |my )?(?:this |current |active |selected )?task", plain,
    ) or re.fullmatch(r"what(?: s| is) (?:this|the current|the active|the selected) task about", plain):
        return "context", ""
    if re.fullmatch(
        r"(?:is|are) (?:my |the )?(?:website|websites|memo|memos|task|tasks) (?:finished|done|ready|complete)",
        plain,
    ) or re.fullmatch(
        r"(?:any updates?|what(?: s| is) the status|what are the updates|status|updates?) (?:on |of |for )?(?:my |the )?"
        r"(?:website|websites|memo|memos|task|tasks)",
        plain,
    ):
        kind = re.search(r"\b(website|memo|task)s?\b", plain).group(1)
        return ("overview" if re.search(r"\b(?:websites|memos|tasks)\b", plain) else "status"), kind
    match = re.fullmatch(rf"{SWITCH_PHRASE}\s+(.+)", plain)
    if match:
        target = match[1]
        if re.search(r"\b(?:task|website|memo)\b", target):
            return "switch", target
    return None


def voice_job_command(runner, text, client):
    if not isinstance(text, str) or len(text) > 1000:
        raise ValueError("Voice command must be text of up to 1,000 characters")
    if not isinstance(client, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", client):
        raise ValueError("Invalid voice client")
    command = parse(text)
    if command is None:
        return None
    action, target = command
    if action in {"ask_task_documents", "build_task_website", "milestone_progress", "last_task_question"}:
        return None
    if action == "attach_task_corpus":
        return "Use the corpus registry to attach a source to a draft."
    if action == "create_draft":
        try:
            draft = runner.create_draft(client, target)
        except ValueError as exc:
            return str(exc)
        return f"Selected draft task {draft['title']}. It needs a brief and source before it can run."
    if action in {"preview", "send_preview"}:
        return job_preview(runner, client, target)
    if action == "unresolved_progress":
        selected = runner.selected_job(client)
        if not selected:
            return "No saved session is selected. Which task do you mean?"
        title = runner.status(selected)["title"]
        return f"The selected session is {title}. Did you mean that task?"
    if action == "create_reviewer":
        try:
            details = runner.create("reviewer", "ai222-finals", "AI222 finals reviewer", select_for=client)
        except ValueError as exc:
            return str(exc)
        return progress(details)
    if action == "rename":
        selected = runner.selected_job(client)
        if not selected:
            return "No saved session is selected. Say list sessions, then switch to a session."
        if not target:
            return "Say rename this task to, followed by the new name."
        try:
            title = runner.rename(selected, target)
        except ValueError as exc:
            return str(exc)
        except KeyError:
            return "The selected report session could not be found."
        return f"Renamed the selected task to {title}."
    jobs = runner.list_jobs()
    if action == "delete_task":
        label = re.sub(r"^(?:the |my )", "", target)
        selected = runner.selected_job(client)
        if label in {"this task", "current task", "active task", "selected task"}:
            matches = [job for job in jobs if job["id"] == selected]
        else:
            name = re.sub(r"^task(?: named| called| number)? +| +task$", "", label)
            number = task_number(name)
            matches = (jobs[number - 1:number] if number > 0 else []) if number is not None else [
                job for job in jobs if normalize(job["title"]) == name]
        if len(matches) != 1:
            return "Which saved session should I delete? Give its exact name or session number."
        try:
            runner.delete(matches[0]["id"])
        except ValueError as exc:
            return str(exc)
        return f"Deleted the saved session {matches[0]['title']}."
    if action in {"resume_reviewer", "retry_reviewer", "rebuild_reviewer"} or (
            action == "progress" and target == "reviewer"):
        job = next((item for item in reversed(jobs) if item["kind"] == "reviewer"), None)
        if not job:
            return "There is no saved AI222 reviewer job. Say start the AI222 finals reviewer to create it."
        if action != "progress":
            runner.select_job(client, job["id"])
        if action == "retry_reviewer":
            if job["status"] != "blocked":
                return "Only a blocked reviewer job needs a retry. " + progress(runner.status(job["id"]))
            runner.retry(job["id"])
        if action == "rebuild_reviewer":
            if job["status"] != "complete":
                return progress(runner.status(job["id"]))
            runner.revise(job["id"], "Rebuild the reviewer using the pinned sources and verify the new preview.")
        return progress(runner.status(job["id"]))
    if action == "progress":
        selected = runner.selected_job(client)
        return progress(runner.status(selected)) if selected else "No saved session is selected."
    if action in {"find_revision", "switch_revision"}:
        revision = task_number(target)
        matches = [(index, job) for index, job in enumerate(jobs, 1) if job["revision"] == revision]
        if not matches:
            return f"No saved task is currently at revision {target}."
        if action == "switch_revision" and len(matches) == 1:
            _, job = matches[0]
            runner.select_job(client, job["id"])
            return f"Selected session. {job_status(job)}"
        summary = " ".join(job_status(job, index) for index, job in matches[:10])
        if action == "switch_revision":
            return "More than one session matches. Say which session number to select. " + summary
        return summary
    if action == "number_status":
        index = task_number(target)
        if index is not None and 0 < index <= len(jobs):
            return job_status(jobs[index - 1], index)
        return "I couldn't find that session. Say list sessions to hear the options."
    if action == "list":
        return spoken_task_list(jobs)
    if action == "count":
        return spoken_task_count(jobs)
    if action == "running":
        return " ".join(job_status(job, index) for index, job in enumerate(jobs, 1)
                        if job["status"] == "running") or "No saved session is running."
    if action == "context":
        selected = runner.selected_job(client)
        if not selected:
            return "No saved session is selected. Say list sessions, then switch to a session."
        try:
            details = runner.status(selected)
        except KeyError:
            return "The selected report session could not be found."
        return task_context(details)
    if action in {"status", "overview"} or target in {"this task", "current task", "the current task"}:
        selected = runner.selected_job(client)
        matches = [job for job in jobs if target not in {"website", "memo"} or job["kind"] == target]
        current = next((job for job in matches if job["id"] == selected), None)
        if action == "status" and current:
            return progress(runner.status(current["id"])) if current["kind"] == "reviewer" else job_status(current)
        if action == "status" and len(matches) == 1:
            return job_status(matches[0])
        if target or action == "overview":
            return " ".join(job_status(job, index) for index, job in enumerate(jobs, 1)
                            if job in matches) or "I couldn't find a matching report task."
        return "No saved session is selected. Say list sessions, then switch to a session."
    query = re.sub(r"^the\s+", "", target)
    query = re.sub(r"^task\s+", "", query)
    query = re.sub(r"^(?:named|called)\s+", "", query)
    query = re.sub(r"\s+task$", "", query)
    query = re.sub(r"^number\s+", "", query)
    index = task_number(query)
    if index is not None:
        matches = jobs[index - 1:index] if index > 0 else []
    else:
        matches = [job for job in jobs if normalize(job["title"]) == query]
        if not matches:
            matches = [job for job in jobs if query in normalize(job["title"]) or query == job["kind"]]
    if len(matches) > 1:
        return "More than one session matches. Say its number from the list."
    if not matches:
        return "I couldn't find that session. Say list sessions to hear the options."
    job = matches[0]
    runner.select_job(client, job["id"])
    return f"Selected session. {job_status(job)}"


def job_status(job, index=None):
    label = f"Session {index}, " if index is not None else ""
    if job["kind"] == "draft":
        missing = "a brief" if job["collection"] else "a brief and source"
        return f"{label}{job['title'].rstrip('.!?')}. Draft, awaiting {missing}."
    preview = " A preview is available." if job["artifact"] else ""
    return f"{label}{job['title'].rstrip('.!?')}. {job['status']}, revision {job['revision']}.{preview}"


def spoken_task_list(jobs):
    if not jobs:
        return "There are no saved sessions."
    return f"I found {len(jobs)} saved {'session' if len(jobs) == 1 else 'sessions'}. " + " ".join(
        f"Session {index}, {speech_excerpt(job['title'].rstrip('.!?'), 72)}. {job['status']}."
        for index, job in enumerate(jobs, 1)
    )


def spoken_task_count(jobs):
    count = len(jobs)
    return f"There {'is' if count == 1 else 'are'} {count} saved {'session' if count == 1 else 'sessions'}."


def job_preview(runner, client, target):
    job, problem = resolve_preview(runner, client, target)
    if problem:
        return problem
    base = os.getenv("ME4_VOICE_PREVIEW_BASE", "http://127.0.0.1:9010").rstrip("/")
    return f"The saved preview for {job['title']} is {base}/api/report-jobs/{job['id']}/preview"


def resolve_preview(runner, client, target):
    selected = runner.selected_job(client)
    if not selected:
        return None, "No saved session is selected. Which session preview do you mean?"
    job = runner.status(selected)
    title = normalize(job["title"])
    subject = re.sub(r"^(?:the|my) ", "", target)
    subject = re.sub(r" (?:task|website)$", "", subject)
    references = {"review", "reviewer", "finals reviewer", "ai222 reviewer",
                  "ai 222 reviewer", "ai 222 finals reviewer"}
    generic = {"", "it", "this", "in view", "preview", "this task", "current task",
               "selected task", "active task"}
    if (subject not in generic and subject != title
            and (job["kind"] != "reviewer" or subject not in references)):
        return None, f"The selected session is {job['title']}. Did you mean its preview?"
    if not job["artifact"]:
        return None, "This session has no verified preview yet. " + progress(job)
    return job, None


def progress(details):
    parts = [job_status(details)]
    events = [event for event in details["events"] if event["data"].get("revision") == details["revision"]]
    completed = [event["data"]["step"] for event in events if event["kind"] in {"step_done", "step_reused"}]
    started = [event["data"]["step"] for event in events if event["kind"] == "step_started"]
    if completed:
        parts.append(f"Last verified step: {spoken_step(completed[-1])}.")
    if details["kind"] == "reviewer":
        extracted = {step for step in completed if step.startswith("extract deck ")}
        if extracted:
            parts.append(f"Slide text extracted from {len(extracted)} of 5 decks.")
    if details["status"] == "running" and started and started[-1] not in completed:
        parts.append(f"Running: {spoken_step(started[-1])}.")
    if details["status"] == "blocked" and details["error"]:
        parts.append(details["error"])
    return " ".join(parts)


def spoken_step(step):
    match = re.fullmatch(r"(extract|write) deck ([1-5])", step)
    if not match:
        return step
    names = ("Autoencoders", "Variational Autoencoders", "Generative Adversarial Networks",
             "Normalizing Flows", "Flow Matching and Diffusion Models")
    action = "slide extraction" if match[1] == "extract" else "lesson writing"
    return f"{action} for {names[int(match[2]) - 1]}"


def milestone(port, client, after):
    url = f"http://127.0.0.1:{port}/jobs/voice/milestone?client={client}&after={after}"
    with build_opener(ProxyHandler({})).open(url, timeout=3) as response:
        return json.load(response)


async def announce_reviewer_progress(announce, is_idle):
    """Poll only the selected reviewer and speak new milestones while audio is idle."""
    port = os.getenv("ME4_VOICE_JOB_PORT", "")
    client = os.getenv("ME4_VOICE_JOB_CLIENT", "pi-voice")
    if not port.isdecimal() or not 1 <= int(port) <= 65535 or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", client):
        return
    cursor = None
    while True:
        await asyncio.sleep(2)
        if not is_idle():
            continue
        try:
            event = await asyncio.to_thread(milestone, int(port), client, cursor or 0)
        except (OSError, ValueError):
            continue
        if not is_idle():
            continue
        if cursor is not None and event["reply"]:
            await announce(event["reply"])
        cursor = max(cursor or 0, event["cursor"])


def speech_excerpt(text, limit):
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[:limit + 1].rsplit(" ", 1)[0][:limit] + "…"


def task_context(details):
    if details["kind"] == "draft":
        source = details["collection"]
        return job_status(details) + (f" Saved source: {source}." if source else "")
    brief = details["brief"]
    objective = speech_excerpt(brief["objective"], 320)
    parts = [f"The selected {details['kind']} session is {details['status']}, revision {details['revision']}."]
    if details["title"] != brief["objective"][:140]:
        parts.append(f"Name: {details['title']}.")
    parts.append(f"Objective: {objective}")
    if details["collection"]:
        parts.append(f"Saved source: {details['collection']}.")
    guidance = brief.get("guidance", [])
    if guidance:
        parts.append(f"Latest instruction: {speech_excerpt(guidance[-1], 200)}")
    if details["kind"] == "corpus-website":
        parts.append(progress(details))
    elif details["status"] == "blocked" and details.get("error"):
        parts.append(f"Blocked because: {speech_excerpt(details['error'], 160)}")
    return " ".join(parts)


async def route_voice_job(text, call_tool=None):
    """Return a reply for a job command, or None to continue normal routing."""
    port = os.getenv("ME4_VOICE_JOB_PORT")
    command = parse(text)
    path = os.getenv("ME4_VOICE_JOB_DB")
    # Session document lookup requires the explicit scope handled by parse().
    if command and (command[0] in {"list", "count"} or command == ("status", "")) and path:
        try:
            if command[0] == "status":
                return await asyncio.to_thread(read_local_active_task, path)
            jobs = await asyncio.to_thread(read_local_task_list, path)
            return spoken_task_count(jobs) if command[0] == "count" else spoken_task_list(jobs)
        except (OSError, sqlite3.Error, ValueError, ImportError):
            pass
    if not port or command is None:
        return None
    try:
        if not port.isdecimal() or not 1 <= int(port) <= 65535:
            raise ValueError("ME4_VOICE_JOB_PORT must be a loopback port number")
        if command[0] != "send_preview":
            return await asyncio.to_thread(request_voice_reply, int(port), text)
        if call_tool is None:
            return "Telegram delivery is unavailable from this voice session."
        result = await asyncio.to_thread(request_voice_result, int(port), text)
    except (URLError, OSError, ValueError) as exc:
        if isinstance(getattr(exc, "reason", exc), TimeoutError):
            return "The session service took too long to confirm. Ask which session is active."
        return "I couldn't reach the session list right now."
    message = result.get("telegram_text")
    if not message:
        return result["reply"]
    try:
        raw = await call_tool("send_message", {"text": message, "to": "telegram"})
        receipt = raw if isinstance(raw, dict) else json.loads(raw)
    except Exception:
        return "I couldn't confirm Telegram delivery. Check Telegram before asking me to send it again."
    if isinstance(receipt, dict) and receipt.get("ok") is True and type(receipt.get("message_id")) is int:
        return "I sent the verified preview link to Telegram."
    return "Telegram did not confirm delivery. Check Telegram before trying again."


def unclear_reminder_change(text):
    plain = normalize(text)
    return bool(re.search(r"\b(?:reminders?|tasks?|sessions?)\b", plain)
                and re.match(r"^(?:(?:yes|now|please|i want you to|can you) )*"
                             r"(?:delete|remove|clear|empty|rename|add|create)\b", plain))


def read_local_task_list(path):
    from me4_jobs import list_saved_jobs

    uri = Path(path).expanduser().resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=3)) as db:
        db.row_factory = sqlite3.Row
        return list_saved_jobs(db)


def read_local_corpus_selection(path):
    uri = Path(path).expanduser().resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=3)) as db:
        row = db.execute("SELECT corpus FROM corpus_selection WHERE client=?",
                         (os.getenv("ME4_VOICE_JOB_CLIENT", "pi-voice"),)).fetchone()
        return row[0] if row else None


def read_local_active_task(path):
    from me4_jobs import list_saved_jobs

    uri = Path(path).expanduser().resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=3)) as db:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT job FROM job_selection WHERE client=?",
                         (os.getenv("ME4_VOICE_JOB_CLIENT", "pi-voice"),)).fetchone()
        if row:
            for job in list_saved_jobs(db):
                if job["id"] == row["job"]:
                    return job_status(job)
    return "No saved session is selected. Say list sessions to hear the options."


def resolve_voice_rename(text, subject):
    """Keep pronoun renames tied to the last explicitly selected entity."""
    prefix = r"^\s*(?:(?:please|now|and)\s+)*rename\s+(?:it|this one|that one)\b"
    if not re.match(prefix, text, re.I):
        return text, None
    if subject == "task":
        return re.sub(prefix, "Rename this task", text, count=1, flags=re.I), None
    if subject == "corpus":
        return text, None
    return text, "Which saved session or corpus should I rename? Say its name."


def task_corpus_request(text):
    plain = normalize(text)
    use = re.fullmatch(r"(?:(?:please|now) )*use (.+?)(?: corpus| purpose)? for "
                       r"(?:this|the current|the selected) (?:task|session)", plain)
    if use:
        return "this task", use[1]
    match = TASK_CORPUS.fullmatch(plain)
    if not match:
        return None
    target = re.sub(r"^(session)(?= |$)|(?<= )session$", "task", match[1])
    return target, match[2]


def continue_task_corpus_request(text, pending):
    attachment = task_corpus_request(text)
    if attachment and not attachment[1]:
        return text, attachment[0]
    continuation = re.fullmatch(r"(?:to|with) (.+?) corpus", normalize(text))
    if pending and continuation:
        return f"Link {pending} to {continuation[1]} corpus", None
    return text, None


def corpus_name(value):
    value = normalize(value)
    return re.sub(r"\bai\s+(?=\d)", "ai", value)


def historical_weather_question(text):
    words = normalize(text)
    subject = re.search(r"\b(?:typhoons?|hurricanes?|cyclones?|storms?|weather|rainfall|temperatures?)\b",
                        words)
    history = re.search(r"\b(?:ever|on record|historical(?:ly)?|deadliest|strongest|wettest|hottest|"
                        r"coldest|last year|last decade|yesterday|(?:19|20)\d{2})\b", words)
    return bool(subject and history)


async def route_corpus_question(text, was_selected, prefer_tools=False):
    """Use the same selected index as the dashboard."""
    plain = corpus_name(text)
    plain = re.sub(r"^(?:(?:and|now|then|please|okay|ok|i meant) )+", "", plain)
    plain = re.sub(r"^(?:can|could|would) you (?:please )?", "", plain)
    plain = re.sub(r"^switch with (?:the |a )?", "switch to ", plain)
    switch_followup = re.fullmatch(r"(switch to .+? corpus) (?:and then|then|and) (.+)", plain)
    if switch_followup:
        plain = switch_followup[1]
    # These are checks of the live conversation, independent of a saved corpus.
    if re.fullmatch(r"(?:are you (?:there|listening)|(?:do you )?hear me|"
                    r"how are you(?: doing| there)?|hello|hi|hey)(?: fonsi)?", plain):
        return "Yes, I'm here and listening.", was_selected
    plain = re.sub(r"^least (?=(?:all |the |my |your )?(?:corpora|corpuses)\b)", "list ", plain)
    if re.match(r"^(?:switch|change|go|select|open|use)\b", plain):
        plain = re.sub(r"\bfinal scorpus$", "finals corpus", plain)
        plain = re.sub(r"\b(?:corura|corpura|orpus|purpose)$", "corpus", plain)
    list_command = re.fullmatch(
        r"(?:(?:i meant |please |can you )?(?:only )?(?:list|show(?: me)?|what are) "
        r"|i meant )(?:all )?(?:the |my |your )?(?:available )?(?:corpora|corpuses)"
        r"(?: (?:that |do )?you (?:have(?: access(?: to)?)?|can (?:access|search)))?"
        r"(?: (?:via|through|in) (?:your |the )?(?:rag(?: system)?|rack))?(?: right now)?", plain,
    )
    status = corpus_status_request(plain)
    default = re.fullmatch(r"(?:(?:what|which)(?: s| is) (?:your |the )?)?"
                           r"default (?:corpus|corpora|corporate)", plain)
    normal_mode = re.fullmatch(r"(?:go back to|switch to|return to) (?:the )?normal (?:mode|conversation)|"
                               r"exit corpus mode", plain)
    leave = re.fullmatch(r"(?:exit|leave|stop using)(?: (?:the |my )?(.+))?", plain)
    generic_exit = {"", "corpus", "the corpus", "current corpus", "active corpus",
                    "selected corpus", "this corpus", "corpus mode", "normal mode"}
    local_exit = os.getenv("ME4_VOICE_JOB_DB")
    if local_exit and (normal_mode or leave and corpus_name(leave[1] or "") in generic_exit):
        try:
            await asyncio.to_thread(clear_local_corpus_selection, local_exit)
            return "I left the corpus. Normal voice routing is restored.", False
        except (OSError, sqlite3.Error, ValueError):
            # The HTTP registry is still available on deployments without local access.
            pass
    rename_request = re.search(r"\brename\b", text, re.I)
    rename_text = text[rename_request.start():] if rename_request else ""
    prefix = corpus_name(text[:rename_request.start()]) if rename_request else ""
    referenced = re.fullmatch(r"(?:for )?(?:(?:the|my) )?(.+?) (?:corpus|corpora|corpuses)", prefix)
    rename = re.fullmatch(
        r"rename\s+(?:(?:the|this|my)\s+)?"
        r"(?:(?:(?P<before>.+?)\s+)?(?:corpus|corpora|corpuses)"
        r"(?:\s+(?P<after>.+?))?|(?P<bare>.+?))"
        r"\s+(?:to|as)\s+(?:just\s+)?(?P<new>.+?)\s*[.!?]*\s*", rename_text, re.I | re.S,
    )
    corpus_rename = bool(rename_request and (
        re.search(r"\b(?:corpus|corpora|corpuses|ai\s*\d+)\b", plain)
        or re.match(r"rename\s+(?:it|this one|that one)\b", rename_text, re.I)))
    if not corpus_rename:
        rename = None
    if corpus_rename and not rename:
        return "Tell me which corpus to rename and what its new name should be.", was_selected
    switch = re.fullmatch(r"(?:switch to|go to|select|open|use) (?:the )?(?:separate )?"
                          r"(.+?) corpus", plain)
    if not switch:
        switch = re.fullmatch(r"switch to (?:the )?(.+)", plain) or re.fullmatch(
            r"(?:go to|select|open|use) (ai\d+(?: finals)?)", plain)
    switch_like = re.match(r"^(?:switch(?: to)?|change (?:to|corpus)|go to|select|open|use)\b", plain)
    use = re.search(r"\b(?:answer from|search|query) (?:the )?(?:separate )?(.+?) (?:corpus|course)\b", plain)
    describe = re.fullmatch(r"(?:what(?: s| is) (?:inside|in)|what does|describe|tell me about) "
                            r"(?:the |my )?(.+?)(?: corpus)?(?: contain)?", plain)
    if describe and not ("corpus" in plain or re.search(r"\bai\d+ finals\b", plain)):
        describe = None
    compare = re.fullmatch(r"(?:compare|what(?: s| is) the difference between) (.+?) "
                           r"(?:and|versus|vs) (.+)", plain)
    if compare and not ("corpus" in plain or re.search(r"\bai\d+ (?:final|finals)\b", plain)):
        compare = None
    multi = re.fullmatch(r"(?:search|query) (?:both )?(.+?) (?:and|plus) (.+?) (?:for|about) (.+)", plain)
    describe_all = re.fullmatch(
        r"(?:describe|tell me about) (?:in one sentence )?"
        r"(?:(?:all (?:\w+ )?|the |your )?(?:corpora|corpuses)|all (?:three|3))"
        r"(?: for me)?(?: in one sentence)?", plain,
    )
    describe_active = re.fullmatch(
        r"what(?: s| is) (?:the |this )?(?:(?:current|active|selected) )?corpus about"
        r"|(?:summarize|describe)(?: to me)?(?: what)?(?: (?:the )?contents of)?"
        r" (?:the |your |this )?(?:current |active |selected )?(?:corpus|purpose)(?: contain[s]?)?(?: for me)?"
        r"|(?:using|from|in) (?:the |this )?(?:(?:active|current|selected) )?corpus"
        r" (?:summarize|describe)(?: (?:its |the )?contents)?", plain)
    pdf_count = re.search(r"\b(?:how many|count (?:the )?(?:number of )?)\s*pdf(?: files?|s)\b", plain)
    explicit_switch = switch_like and (re.search(r"\b(?:corpus|corpora|corpuses|ai\d+)\b", plain)
                                       or plain.startswith(("switch to", "change corpus")) or plain == "switch")
    uncertain_control = re.match(r"^which\b.*\bcorpus$", plain) or (
        rename_request and re.search(r"\bcore codes\b", plain))
    uncertain_exit = re.fullmatch(r"except (?:the )?(.+)", plain)
    explicit = (list_command or status or default or leave or switch or use or rename or describe or compare
                or describe_all or describe_active or pdf_count or explicit_switch or uncertain_control or normal_mode or multi)
    ordinary = re.match(
        r"^(?:(?:what(?: s| is)|tell me) (?:the )?(?:time|date|weather)(?:\b|$)|"
        r"(?:weather|time|date)\b|what (?:time|day) is it\b|"
        r"(?:turn|switch) (?:on|off)\b|(?:turn|switch) .+ (?:on|off)$|"
        r"(?:set|start|cancel|stop|pause|resume) (?:a |the |my )?(?:timer|alarm|music)\b|"
        r"(?:which is (?:farther|further|closer|nearer)|how far is)\b|"
        r"(?:answer normally|answer outside (?:the |this )?corpus)\b)",
        plain,
    )
    evidence_requested = re.search(
        r"\b(?:according to|based on|sources?|citations?|cite|slides?|decks?|lectures?|"
        r"notebooks?|course materials?|indexed documents?|(?:same|active|current|selected|this)"
        r" (?:source|deck|corpus))\b", plain,
    )
    corpus_question = re.match(
        r"^(?:what|which|why|where|when|how|who|is|are|does|do|did|can|could|"
        r"compare|differentiate|distinguish|find|explain|show|describe|summarize|"
        r"tell me|give me|trace|cite|according to)\b", plain,
    )
    if not explicit:
        if (ordinary or calendar_question(text) or historical_weather_question(text)
                or (prefer_tools and not evidence_requested)):
            return None, was_selected
        if not evidence_requested:
            if not corpus_question:
                return None, was_selected
            if local_exit:
                try:
                    was_selected = bool(await asyncio.to_thread(read_local_corpus_selection, local_exit))
                except (OSError, sqlite3.Error, ValueError):
                    pass
            if not was_selected and local_exit:
                return None, False
    port = os.getenv("ME4_VOICE_JOB_PORT", "")
    if not port.isdecimal() or not 1 <= int(port) <= 65535:
        return (("The corpus registry is unavailable.", was_selected)
                if explicit or evidence_requested or was_selected else (None, False))

    async def request(**fields):
        return await asyncio.to_thread(corpus_request, int(port), fields)

    try:
        inventory = await request()
        active = inventory["active_corpus"]
        entries = {row["id"]: row["title"] for row in inventory["corpora"]}
        aliases = {"acid plant": "ai221-enriched", "ai221": "ai221-enriched",
                   "ai221 acid plant": "ai221-enriched"}

        def resolve(name):
            name = re.sub(r"^(?:the|my) ", "", name)
            spoken_name = re.sub(r"^purpose (?=(?:one|two|three|four|five|six|seven|eight|nine|ten|[0-9]+)$)",
                                 "corpus ", name)
            candidates = [name, re.sub(r"^corpus ", "", name),
                          re.sub(r" (?:corpus|corpora|corpuses|repo|repository)$", "", name), spoken_name]
            for candidate in dict.fromkeys(candidates):
                matches = [key for key, title in entries.items()
                           if candidate in {corpus_name(key), corpus_name(title)} or aliases.get(candidate) == key]
                if matches:
                    return matches
            return []

        def resolve_readonly(name):
            matches = resolve(name)
            if matches:
                return matches
            name = re.sub(r"^(?:the|my) ", "", name)
            name = re.sub(r" (?:corpus|corpora|corpuses)$", "", name)
            return [key for key, title in entries.items() if name and corpus_name(title).startswith(name + " ")]
        if list_command:
            return ("Available corpora: " + ", ".join(entries.values()) + "."
                    if entries else "No searchable corpora are registered."), bool(active)
        if status or default:
            if default and not active and "ai221-enriched" in entries:
                return (f"No corpus is selected. Ordinary reference questions use {entries['ai221-enriched']}.",
                        False)
            return (f"The selected corpus is {entries[active]}." if active else
                    "No corpus is selected. Normal voice routing is active."), bool(active)
        if normal_mode:
            if active:
                await request(selection=None)
            return "Normal conversation is active.", False
        if leave:
            target = corpus_name(leave[1] or "")
            if target not in generic_exit and active not in resolve(target):
                if not active and not was_selected and "corpus" not in target:
                    return None, False
                if active:
                    return f"The selected corpus is {entries[active]}. Say exit the current corpus to leave it.", True
                return "No corpus is selected.", False
            if not active:
                return "No corpus is selected.", False
            await request(selection=None)
            return "I left the corpus. Normal voice routing is restored.", False
        if describe_all or describe_active:
            if describe_active and not active:
                return "No corpus is selected. Say list corpora to hear the available names.", False
            keys = list(entries) if describe_all else [active]
            if not keys:
                return "No searchable corpora are registered.", False
            result = await request(describe=keys)
            return result["reply"], bool(active)
        if pdf_count and not switch:
            if not active:
                return "No corpus is selected. Say list corpora to hear the available names.", False
            result = await request(pdf_count=active)
            return result["reply"], True
        if describe or compare:
            matches = [resolve_readonly(name) for name in (compare or describe).groups()]
            if any(len(group) != 1 for group in matches):
                return "I couldn't identify the corpus name. Say list corpora to hear the available names.", bool(active)
            result = await request(describe=[group[0] for group in matches])
            return result["reply"], bool(active)
        if multi:
            matches = [resolve_readonly(name) for name in multi.groups()[:2]]
            if any(len(group) != 1 for group in matches) or matches[0] == matches[1]:
                return "Which two corpora should I search? Say list corpora to hear their names.", bool(active)
            result = await request(question=multi[3], corpora=[group[0] for group in matches])
            return result["reply"], bool(active)
        if switch or use or rename:
            target = (switch or use)[1] if not rename else corpus_name(
                rename["before"] or rename["after"] or rename["bare"] or "")
            if switch and re.search(r"\band\s+(?:turn|set|play|send|open|switch)\b", target):
                return "I heard a corpus switch and another command. Which corpus should I select first?", bool(active)
            if rename and target in {"it", "this one", "that one"} and referenced:
                target = referenced[1]
            if rename and target in {"", "it", "this one", "that one", "current", "active", "selected"}:
                matches = [active] if active else []
            else:
                matches = resolve(target)
            if len(matches) != 1:
                return "I couldn't identify that corpus. Say list corpora to hear the available names.", bool(active)
            if rename:
                updated = await request(corpus=matches[0], rename=rename["new"])
                return f"Renamed the corpus to {updated['title']}.", bool(active)
            active = matches[0]
            try:
                confirmed = await request(selection=active)
            except (TimeoutError, URLError) as exc:
                if not isinstance(getattr(exc, "reason", exc), TimeoutError):
                    raise
                confirmed = await request()
            if confirmed.get("active_corpus") != active:
                return "I couldn't confirm that switch. Ask which corpus is active before continuing.", bool(
                    confirmed.get("active_corpus"))
            if switch_followup:
                reply, selected = await route_corpus_question(switch_followup[2], True)
                return f"{entries[active]} corpus selected. {reply or 'Ask your next question.'}", selected
            if not use or len(plain[use.end():].strip()) == 0 or not re.search(
                    r"\b(?:what|which|why|where|when|how|compare|find|explain)\b",
                    plain[use.end():]):
                return f"{entries[active]} corpus selected. Ask your question.", True
        if active is None:
            if explicit_switch or uncertain_control:
                return "Which corpus should I switch to? Say list corpora to hear the available names.", False
            return None, False
        if explicit_switch or uncertain_control:
            return f"I couldn't identify the target corpus. {entries[active]} is still selected.", True
        if uncertain_exit and active in resolve(uncertain_exit[1]):
            return f"Did you mean to exit {entries[active]}? Say exit the current corpus.", True
        if not (use or corpus_question or evidence_requested):
            return None, True
        if re.search(r"\b(?:differentiate|compare|distinguish|explain|summarize|describe)(?: between)?$", plain):
            return f"I have {entries[active]} selected. What would you like me to compare or explain?", True
        result = await request(question=text, corpus=active)
        return result["reply"], True
    except (OSError, ValueError, KeyError):
        if explicit or evidence_requested or was_selected:
            return "I couldn't reach the corpus service. Please retry.", was_selected
        return None, False


def corpus_request(port, fields):
    request = Request(f"http://127.0.0.1:{port}/jobs/voice/corpus",
                      json.dumps({"client": os.getenv("ME4_VOICE_JOB_CLIENT", "pi-voice"), **fields}).encode(),
                      {"Content-Type": "application/json"})
    opener = build_opener(ProxyHandler({}))
    if "selection" in fields:
        timeouts = (20,)
    else:
        timeouts = (45,) if "question" in fields else (8,) if "rename" in fields else (2, 5)
    for index, timeout in enumerate(timeouts):
        try:
            with opener.open(request, timeout=timeout) as response:
                return json.load(response)
        except (TimeoutError, URLError) as exc:
            if index == len(timeouts) - 1 or not isinstance(getattr(exc, "reason", exc), TimeoutError):
                raise


def clear_local_corpus_selection(path):
    uri = Path(path).expanduser().resolve().as_uri() + "?mode=rw"
    with closing(sqlite3.connect(uri, uri=True, timeout=4)) as db, db:
        db.execute("DELETE FROM corpus_selection WHERE client=?",
                   (os.getenv("ME4_VOICE_JOB_CLIENT", "pi-voice"),))


def request_voice_reply(port, text):
    return request_voice_result(port, text)["reply"]


def request_voice_result(port, text):
    url = f"http://127.0.0.1:{port}/jobs/voice"
    payload = json.dumps({"text": text, "client": os.getenv("ME4_VOICE_JOB_CLIENT", "pi-voice")}).encode()
    request = Request(url, payload, {"Content-Type": "application/json"})
    command = parse(text)
    timeout = 180 if command and command[0] == "ask_task_documents" else TASK_REQUEST_TIMEOUT
    with build_opener(ProxyHandler({})).open(request, timeout=timeout) as response:
        return json.load(response)
