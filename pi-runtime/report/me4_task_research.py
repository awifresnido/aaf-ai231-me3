"""Collect evidence and publish a cited synthesis for a selected research draft."""
from contextlib import closing
from datetime import datetime, timezone
from html import escape, unescape
import hashlib
import json
import re
from urllib.error import URLError
from urllib.request import Request, urlopen

from me4_jobs import digest, encode
from me4_task_continuity import is_workflow_turn
from me4_voice_intents import normalize


TIMESERIES_DOC = "https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html"


def requests_validation_check(question):
    plain = normalize(question)
    return bool(re.search(r"\b(?:test|check|validation|validate|verify)\b", plain)
                and re.search(r"\bbefore (?:deploy(?:ment|ing)?|relying on|using .* in operation)\b", plain))


def validate_operational_check(result, bullets):
    detail = result["validation_check"]
    index = detail["bullet"]
    if type(index) is not int or not 1 <= index <= len(bullets):
        raise ValueError("Invalid validation bullet")
    data, method, measure = (normalize(detail[key]) for key in ("data", "method", "measure"))
    bullet = normalize(bullets[index - 1]["text"])
    if (any(not part or part not in bullet for part in (data, method, measure))
            or len({data, method, measure}) != 3
            or not re.search(r"\b(?:rmse|mae|mape|error|bias|calibration|coverage|latency|failure rate|"
                             r"accuracy|precision|recall|false alarms?|miss rate|reliability)\b", measure)):
        raise ValueError("Validation needs evaluation data, a procedure and an outcome measure")


def fetch(url):
    request = Request(url, headers={"User-Agent": "ME4-task-research"})
    with urlopen(request, timeout=12) as response:
        return response.read(512_000).decode("utf-8")


def web_evidence(question, bundle):
    if re.search(r"TimeSeriesSplit|time[- ](?:ordered|series)|chronological splits", question, re.I):
        page = fetch(TIMESERIES_DOC)
        text = " ".join(unescape(re.sub(r"<[^>]+>", " ", page)).split())
        index = text.lower().find("provides train/test indices")
        if index < 0:
            raise ValueError("TimeSeriesSplit documentation text missing")
        return {"locator": TIMESERIES_DOC, "excerpt": text[index:index+670]}
    candidates = bundle.lookup_web(question)
    if not candidates:
        raise ValueError("No cited web evidence")
    return {"locator": candidates[0]["url"], "excerpt": candidates[0]["excerpt"]}


def github_evidence(question):
    repository = re.search(r"\b([\w.-]+/[\w.-]+)\b", question)
    file = re.search(r"\b([\w.-]+(?:/[\w.-]+)+\.py)\b", question)
    if re.search(r"scikit-learn", question, re.I) and "timeseriessplit" in question.lower():
        repo, path, symbol = "scikit-learn/scikit-learn", "sklearn/model_selection/_split.py", "class TimeSeriesSplit"
    elif repository and file:
        repo, path, symbol = repository[1], file[1], None
    else:
        raise ValueError("State the public GitHub repository and file path")
    if any(part in (".", "..") for part in (repo + "/" + path).split("/")):
        raise ValueError("Invalid GitHub path")
    commit = json.loads(fetch(f"https://api.github.com/repos/{repo}/commits?path={path}&per_page=1"))[0]["sha"]
    if not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise ValueError("Invalid GitHub revision")
    lines = fetch(f"https://raw.githubusercontent.com/{repo}/{commit}/{path}").splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith(symbol)), None) if symbol else 0
    if start is None or not lines:
        raise ValueError("Requested implementation is missing from the pinned file")
    behavior = ""
    if symbol:
        split = next((i for i in range(start, len(lines))
                      if "for test_start in test_starts:" in lines[i]), None)
        if split is not None:
            end = min(len(lines), split + 9)
            start = split
            if any("yield indices[:train_end], indices[test_start" in line for line in lines[start:end]):
                behavior = "The implementation yields training indices before each test window. "
        else:
            end = min(len(lines), start + 20)
    else:
        end = min(len(lines), start + 20)
    return {"locator": f"https://github.com/{repo}/blob/{commit}/{path}#L{start+1}-L{end}",
            "excerpt": behavior + "\n".join(lines[start:end])}


def research_turn(runner, client, command, question, *, bundle, model, expected_task=None):
    job = runner.selected_job(client)
    if not job:
        return "Select a draft task first."
    task = runner.status(job)
    if expected_task and (task["id"], task["collection"]) != expected_task:
        return "The selected task or its source changed. Please ask again."
    if task["status"] == "complete":
        return f"{task['title']} already has a saved deliverable."
    if task["kind"] != "draft" or task["status"] != "draft":
        return "Select an editable research draft."
    if command == "revise_research":
        brief = dict(task["brief"], objective=question)
        with runner.transaction() as db:
            changed = db.execute("UPDATE jobs SET brief=?,revision=revision+1 "
                                 "WHERE id=? AND status='draft' AND revision=?",
                                 (encode(brief), job, task["revision"]))
            if not changed.rowcount:
                return "The task changed while I was updating the brief. Please repeat the revision."
            runner.event(db, job, "research_brief_revised", {"objective": question})
        return f"Updated the brief for {task['title']} and kept its saved evidence."
    if not task["collection"]:
        return f"{task['title']} has no source attached. Attach a corpus to the task first."
    if command == "finish_research":
        title = re.split(r"[.!?]\s+|,\s+", re.sub(r"^(?:finish|complete)\s+", "", question, flags=re.I), 1)[0]
        title, selected_title = normalize(title), normalize(task["title"])
        if title not in {selected_title, "the " + selected_title, "this task", "it"}:
            return f"The selected task is {task['title']}. Select the task you want to finish."
    if command in ("research_web", "research_github"):
        kind = command.removeprefix("research_")
        try:
            evidence = web_evidence(question, bundle) if kind == "web" else github_evidence(question)
        except (OSError, ValueError, KeyError, IndexError) as error:
            with runner.transaction() as db:
                runner.event(db, job, "research_failed", {"kind": kind, "error": type(error).__name__})
            return f"I couldn't verify the {kind} source. The task is still a draft."
        evidence.update(kind=kind, question=question, retrieved_at=datetime.now(timezone.utc).isoformat())
        with runner.transaction() as db:
            if db.execute("SELECT 1 FROM jobs WHERE id=? AND status='draft' AND collection=?",
                          (job, task["collection"])).fetchone() is None:
                return "The task or its source changed during the lookup. Please ask again."
            runner.event(db, job, "research_evidence", evidence)
        return f"Saved verified {kind} evidence for {task['title']}. {evidence['excerpt'][:350]} Source: {evidence['locator']}"

    with closing(runner.connect()) as db:
        rows = db.execute("SELECT seq,kind,data FROM events WHERE job=? ORDER BY seq", (job,)).fetchall()
    last_attachment = max((row["seq"] for row in rows if row["kind"] == "corpus_attached"), default=0)
    evidence = []
    for row in rows:
        if row["seq"] < last_attachment:
            continue
        data = json.loads(row["data"])
        if (row["kind"] == "task_answer" and data["collection"] == task["collection"]
                and not is_workflow_turn(data.get("question", ""))):
            source = data.get("evidence")
            if source:
                excerpt = source["excerpt"]
                locator = source["locator"]
                if data.get("citations"):
                    excerpt += "\nCited report answer: " + data["answer"]
                    locator += ", " + ", ".join(c for c in data["citations"] if c != locator)
                    locator = locator.rstrip(", ")
                evidence.append(dict(kind="report", locator=locator, excerpt=excerpt))
            elif data.get("citations"):
                evidence.append(dict(kind="report", locator=", ".join(data["citations"]), excerpt=data["answer"]))
        elif row["kind"] == "research_evidence":
            evidence.append(data)
    required = {"report", "web"}
    if command in {"review_research", "preview_research"} or re.search(
            r"\b(?:github|repository|permalink|all three sources)\b", question, re.I):
        required.add("github")
    evidence = [next((row for row in reversed(evidence) if row["kind"] == kind), None)
                for kind in sorted(required)]
    if any(row is None for row in evidence):
        missing = required - {row["kind"] for row in evidence if row}
        return "The task is still a draft. Missing verified evidence from: " + ", ".join(sorted(missing)) + "."
    sources = [dict(row, id=f"S{i}") for i, row in enumerate(evidence, 1)]
    references = "\n".join(f"{row['id']} ({row['kind']}): {row['locator']}" for row in sources)
    objective = task["brief"].get("objective", "")
    if command == "preview_research":
        return references + ("\nCurrent scope: " + objective if objective else "") + "\nThe task is still a draft."
    metrics = {}
    if re.search(r"\b(?:two|both) (?:reported )?rmse? values\b", question, re.I):
        report = next(source for source in sources if source["kind"] == "report")
        for label, pattern in {
            "test": r"test RMSE from [\d.]+°C .{0,60}? to ([\d.]+)°C|([\d.]+)°C test RMSE",
            "mean": r"mean RMSE to ([\d.]+)°C|([\d.]+)°C mean RMSE",
        }.items():
            match = re.search(pattern, report["excerpt"])
            if not match:
                return f"The task is still a draft. I couldn't verify the {label} RMSE in the saved report evidence."
            metrics[label] = next(value for value in match.groups() if value)
    validation = requests_validation_check(question)
    format_instruction = (
        ' Also return a "validation_check" object with "bullet" (1-based index), "data", "method", and '
        '"measure". Use concrete evaluation data, a procedure and a performance metric. Copy each short '
        'phrase verbatim into that bullet. Propose a test to run, and distinguish it from prior findings '
        'and data-format prerequisites.' if validation else "")
    try:
        result = model(encode({"inputs": {"question": question, "objective": objective, "sources": sources,
            "required_report_metrics": metrics,
            "instructions": 'Return {"bullets":[{"text":"plain text","citations":["S1"]}]} with exactly 3 bullets. '
            "Use only these saved excerpts. Cite the relevant source IDs in each bullet and use all supplied "
            "IDs across the three bullets. Distinguish report findings from external guidance and reusable code. "
            "Do not include URLs or citation markers in the text fields." + format_instruction}}))
        bullets = result["bullets"]
        allowed = {row["id"] for row in sources}
        if not isinstance(bullets, list) or len(bullets) != 3:
            raise ValueError("Expected three bullets")
        seen = set()
        lines = []
        for i, bullet in enumerate(bullets, 1):
            text, citations = bullet["text"].strip(), bullet["citations"]
            if (not text or re.search(r"https?://", text) or not isinstance(citations, list)
                    or not citations or not set(citations) <= allowed):
                raise ValueError("Bullet lacks verified references")
            seen.update(citations)
            lines.append(f"{i}. {text} " + " ".join(f"[{ref}]" for ref in dict.fromkeys(citations)))
        if seen != allowed:
            raise ValueError("Synthesis does not cover all sources")
        if validation:
            validate_operational_check(result, bullets)
        if metrics:
            report_id = report["id"]
            report_text = " ".join(bullet["text"] for bullet in bullets if report_id in bullet["citations"])
            for label, value in metrics.items():
                if not re.search(rf"\b{re.escape(value)}\s*(?:°\s*C|degrees Celsius)\s+(?:as\s+)?"
                                 rf"(?:the\s+)?{label}\s+RMSE\b|\b{label}\s+RMSE\s+(?:of\s+|was\s+)?"
                                 rf"{re.escape(value)}\b", report_text, re.I):
                    raise ValueError("A requested RMSE claim is missing or mislabeled")
        answer = "\n".join(lines)
    except (URLError, TimeoutError, TypeError, ValueError, KeyError):
        return "I couldn't verify a synthesis using every requested source. The task is still a draft."
    if command == "review_research":
        return answer + "\n" + references
    body = ("<!doctype html><meta charset=utf-8><title>" + escape(task["title"]) + "</title><h1>"
            + escape(task["title"]) + "</h1><pre>" + escape(answer + "\n\n" + references) + "</pre>").encode()
    version = f"{task['revision']}-{digest([answer, sources])[:16]}"
    with runner.transaction() as db:
        current = db.execute("SELECT status,revision,collection FROM jobs WHERE id=?", (job,)).fetchone()
        latest = db.execute("SELECT max(seq) FROM events WHERE job=?", (job,)).fetchone()[0]
        if current is None or tuple(current) != ("draft", task["revision"], task["collection"]) or latest != rows[-1]["seq"]:
            return "The task changed while I was drafting. Ask me to finish it again."
        folder = runner.root / job / version
        folder.mkdir(parents=True, exist_ok=True)
        runner.write(folder / "index.html", body)
        runner.write(folder / "manifest.json", encode({"index.html": hashlib.sha256(body).hexdigest()}).encode())
        if (folder / "index.html").read_bytes() != body:
            raise OSError("Saved checklist failed verification")
        brief = dict(task["brief"], objective=task["brief"].get("objective") or question)
        db.execute("UPDATE jobs SET status='complete',artifact=?,brief=? WHERE id=?", (version, encode(brief), job))
        runner.event(db, job, "published", {"artifact": version, "sources": sources})
    return answer + "\n" + references + "\nSaved the checklist and marked the task complete."
