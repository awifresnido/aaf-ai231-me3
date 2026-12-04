"""Persist resumable voice operations in the report task database."""

from contextlib import closing
import re
from uuid import uuid4


class ReplyFence:
    """Invalidate asynchronous voice replies when a later turn takes ownership."""

    def __init__(self):
        self.generation = 0

    def advance(self):
        self.generation += 1
        return self.generation

    def current(self, ticket):
        return ticket == self.generation


def initialize(runner):
    with runner.transaction() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS task_pending (
            client TEXT, job TEXT, collection TEXT, action TEXT, request TEXT,
            token TEXT, reason TEXT, PRIMARY KEY(client, job, action))""")


def remember(runner, client, task, action, request):
    token = uuid4().hex
    with runner.transaction() as db:
        db.execute("""INSERT OR REPLACE INTO task_pending
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
                   (client, task["id"], task["collection"], action, request, token, "Interrupted or unfinished"))
    return token


def settle(runner, token, reason=None):
    with runner.transaction() as db:
        if reason:
            db.execute("UPDATE task_pending SET reason=? WHERE token=?", (reason, token))
        else:
            db.execute("DELETE FROM task_pending WHERE token=?", (token,))


def pending(runner, client, task):
    with closing(runner.connect()) as db:
        return db.execute("""SELECT action, request, reason FROM task_pending
            WHERE client=? AND job=? AND collection IS ?
            ORDER BY (action='finish_research') DESC, rowid DESC LIMIT 1""",
                          (client, task["id"], task["collection"])).fetchone()


def task_reentry(text):
    prefix = re.match(r"^\s*(?:(?:okay|ok|now|so)[, .]+)*"
                      r"(?:back to|return to|going back to) (?:the|this|our) task\b[,.!:?\s]*",
                      text, re.I)
    if not prefix:
        return None
    request = text[prefix.end():].strip()
    if re.fullmatch(r"use .+ as (?:its|the|a) source[.!?]*", request, re.I):
        return request.rstrip(".!?") + " for this task"
    return request


def side_turn(text):
    plain = " ".join(re.findall(r"\w+", text.casefold()))
    if re.fullmatch(r"(?:thanks |thank you )?(?:by the way )?"
                    r"(?:what time is it(?: now)?|what s the time(?: now)?|tell me the time)", plain):
        return "time"
    if re.fullmatch(r"thanks|thank you|okay thanks|ok thanks", plain):
        return "thanks"
    return None


def followup(text):
    plain = " ".join(re.findall(r"\w+", text.casefold()))
    plain = re.sub(r"^(?:and |so |okay |ok |please )+", "", plain)
    if re.fullmatch(r"which corpus did you attach to (?:this|the) task|"
                    r"what corpus is attached to (?:this|the) task", plain):
        return "task_source_status", ""
    if re.fullmatch(r"(?:please )?(?:try again|retry|resume|continue)(?: (?:the task|where you left off|please))?"
                    r"|try again searching for the answer in the corpus", plain):
        return "retry_task", ""
    task = r"(?:(?:this|the|our|my|current) )?(?:task|draft|brief|checklist|deliverable)"
    remainder = r"(?: (?:for|on|in) " + task + r")?"
    if re.fullmatch(r"(?:is that your final reply )?you still have work to do"
                    r"|(?:what (?:s|is) (?:still )?(?:left|pending|missing)|"
                    r"what (?:do we|do you|needs? to) (?:still )?(?:need to )?(?:do|finish))" + remainder +
                    r"|(?:where did we leave off|how far along (?:are we|are you))" + remainder +
                    r"|(?:is|are) (?:it|we|" + task + r") (?:done|ready|complete|finished|saved)(?: yet)?"
                    r"|(?:did you|have you) (?:finish|finished|save|saved|publish|published) (?:it|" + task + r")(?: yet)?"
                    r"|(?:what (?:s|is)|show me|give me) (?:the )?(?:status|progress)(?: (?:of|on|for) " + task + r")?"
                    r"|what (?:s|is) blocking (?:" + task + r"|completion)", plain):
        return "task_continuity_status", ""
    return None


def is_workflow_turn(text):
    return bool(followup(text) or followup(re.sub(
        r"^\s*(?:for|in|about|regarding) (?:this|the current|the selected) (?:task|session)\s*[,.:]?\s*",
        "", text, flags=re.I)))


def dispatch(runner, client, action, request, execute):
    job_id = runner.selected_job(client)
    task = runner.status(job_id) if job_id else None
    if action in {"retry_task", "task_continuity_status"}:
        if task is None:
            return None
        work = pending(runner, client, task)
        if task["status"] == "complete":
            return f"{task['title']} is complete. Its deliverable is saved."
        if action == "task_continuity_status":
            events = [e for e in task["events"] if e["seq"] > max(
                (x["seq"] for x in task["events"] if x["kind"] == "corpus_attached"), default=0)]
            sources = {
                e["data"]["kind"] for e in events if e["kind"] == "research_evidence" and e["data"].get("kind")
            }
            if any(e["kind"] == "task_answer" and not is_workflow_turn(e["data"].get("question", ""))
                   and (e["data"].get("citations") or e["data"].get("evidence"))
                   for e in events):
                sources.add("report")
            saved = (" Saved evidence from " + ", ".join(sorted(sources)) + ".") if sources else ""
            if not task["collection"]:
                return f"{task['title']} is still a draft. Attach a source first."
            if work:
                return f"{task['title']} is still a draft.{saved} {work['reason'].rstrip('.')}. Say try again to resume."
            return f"{task['title']} is still a draft.{saved} Ask me to finish when the evidence you need is saved."
        if work is None:
            return None
        action, request = work["action"], work["request"]
    if task is None or task["kind"] != "draft" or task["status"] != "draft":
        return execute(action, request, task)[0]
    token = remember(runner, client, task, action, request)
    reply, blocker = execute(action, request, task)
    settle(runner, token, blocker)
    return reply
