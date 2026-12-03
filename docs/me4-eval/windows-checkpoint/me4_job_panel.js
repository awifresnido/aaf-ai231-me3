(() => {
    let activeJob = localStorage.me4Job || "";
    let jobs = [];
    let jobSeq = 0;
    let selection = 0;
    let pendingSpeech = null;
    let busy = false;
    const drafts = new Map();
    const fields = ["label", "old", "new", "source"];
    const post = (url, body) => request(url, {
        method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)
    });
    const path = id => "/jobs/" + id;
    const label = job => job.title || job.brief?.objective || job.kind;
    const voice = message => { el("job-voice").textContent = message; };

    function drawList() {
        const list = el("job-list");
        list.replaceChildren(...jobs.map((job, index) => {
            const item = document.createElement("li");
            const button = document.createElement("button");
            button.type = "button";
            button.textContent = (index + 1) + ". " + label(job) + " · " + job.status;
            button.setAttribute("aria-current", String(job.id === activeJob));
            button.onclick = () => select(job.id);
            item.append(button);
            return item;
        }));
    }

    function readUpdate() {
        const correction = Object.fromEntries(fields.map(key => [key, el("correction-" + key).value.trim()]));
        return {text: el("job-update").value, correction: Object.values(correction).some(Boolean) ? correction : null};
    }

    function writeUpdate(draft = {}) {
        el("job-update").value = draft.text || "";
        for (const key of fields) el("correction-" + key).value = draft.correction?.[key] || "";
    }

    function select(id, preserveVoiceMessage = false) {
        if (id === activeJob && id) return;
        if (activeJob) drafts.set(activeJob, readUpdate());
        activeJob = id;
        selection += 1;
        jobSeq = 0;
        pendingSpeech = null;
        if (!preserveVoiceMessage) voice("");
        if (id) localStorage.me4Job = id;
        else localStorage.removeItem("me4Job");
        el("job-detail").hidden = !id;
        el("job-create").hidden = Boolean(id);
        const job = jobs.find(entry => entry.id === id);
        el("job-title").textContent = job ? label(job) : "";
        el("job-status").textContent = id ? "Loading session…" : "";
        el("job-error").textContent = "";
        el("job-events").textContent = "";
        el("job-retry").hidden = true;
        el("job-preview").hidden = el("job-download").hidden = true;
        writeUpdate(drafts.get(id));
        drawList();
        void refreshJob();
    }

    async function refreshList() {
        const view = selection;
        const {jobs: saved} = await request("/jobs", {cache: "no-store"});
        if (view !== selection) return;
        jobs = saved;
        if (activeJob && !jobs.some(job => job.id === activeJob)) select("");
        drawList();
    }

    async function refreshJob() {
        const id = activeJob;
        const view = selection;
        if (!id) return;
        try {
            const data = await request(path(id) + "?after=" + jobSeq, {cache: "no-store"});
            if (view !== selection) return;
            el("job-title").textContent = data.brief.objective;
            el("job-status").textContent = "Revision " + data.revision + " · " + data.status +
                (data.error ? " · " + data.error : "");
            el("job-retry").hidden = data.status !== "blocked";
            el("job-preview").hidden = el("job-download").hidden = !data.artifact;
            if (data.artifact) {
                el("job-preview").href = path(id) + "/preview";
                el("job-download").href = path(id) + "/artifacts/" + data.artifact + "/index.html";
            }
            for (const event of data.events) {
                if (event.seq <= jobSeq) continue;
                jobSeq = event.seq;
                const parts = [event.kind, event.data.step,
                    event.data.revision ? "revision " + event.data.revision : ""].filter(Boolean);
                el("job-events").append(document.createTextNode(parts.join(" · ") + "\n"));
            }
        } catch (error) {
            if (view === selection) el("job-status").textContent = "Session connection unavailable · " + error.message;
        }
    }

    async function poll() {
        try {
            await refreshList();
            await refreshJob();
        } catch (error) {
            el("job-status").textContent = "Session list unavailable · " + error.message;
        } finally {
            setTimeout(poll, 2500);
        }
    }

    async function perform(button, action) {
        if (busy) return false;
        busy = true;
        el(button).disabled = true;
        el("job-error").textContent = "";
        try {
            await action();
            await refreshList();
            await refreshJob();
            return true;
        } catch (error) {
            el("job-error").textContent = error.message;
            return false;
        } finally {
            busy = false;
            el(button).disabled = false;
        }
    }

    async function startJob(kind, objective) {
        const view = selection;
        const created = await post("/jobs", {
            kind, objective, collection: el("job-pilot").checked ? "ai221-enriched" : collection
        });
        jobs = [created, ...jobs.filter(job => job.id !== created.id)];
        if (view === selection) select(created.id);
    }

    async function applyUpdate(id, update) {
        if (!id) throw Error("Open the session you want to update.");
        await post(path(id) + "/updates", update);
        if (activeJob === id && JSON.stringify(readUpdate()) === JSON.stringify(update)) writeUpdate();
        if (JSON.stringify(drafts.get(id)) === JSON.stringify(update)) drafts.delete(id);
    }

    el("job-new").onclick = () => select("");
    el("job-start").onclick = () => {
        pendingSpeech = null;
        return perform("job-start", () => startJob(el("job-kind").value, el("job-brief").value));
    };
    el("job-steer").onclick = () => {
        pendingSpeech = null;
        const id = activeJob;
        const update = readUpdate();
        return perform("job-steer", () => applyUpdate(id, update));
    };
    el("job-retry").onclick = () => {
        const id = activeJob;
        return perform("job-retry", () => post(path(id) + "/retry", {}));
    };

    function reply(message, spoken = true) {
        voice(message);
        if (spoken && "speechSynthesis" in window && typeof SpeechSynthesisUtterance === "function") {
            window.speechSynthesis.cancel();
            window.speechSynthesis.speak(new SpeechSynthesisUtterance(message));
        }
    }

    const normalize = text => text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim();

    function findJob(reference) {
        const query = normalize(reference).replace(/^the\s+/, "").replace(/^(?:job|session)\s+/, "").replace(/\s+(?:job|session)$/, "");
        const numbers = ["one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"];
        const position = /^\d+$/.test(query) ? Number(query) : numbers.indexOf(query) + 1;
        if (position) return jobs[position - 1] ? [jobs[position - 1]] : [];
        const exact = jobs.filter(job => query === normalize(label(job)));
        if (exact.length || !query) return exact;
        return jobs.filter(job => normalize(label(job)).includes(query) || job.kind === query);
    }

    async function command(transcript) {
        const phrases = transcript.trim().replace(/[.!?]+$/, "");
        const plain = normalize(phrases);
        if (plain === "confirm") {
            const pending = pendingSpeech;
            pendingSpeech = null;
            if (!pending || pending.view !== selection) return reply("There is no voice action to confirm.");
            if (pending.type === "start") {
                if (await perform("job-start", () => startJob(el("job-kind").value, el("job-brief").value))) {
                    reply("Job submitted.");
                }
            } else if (await perform("job-steer", () => applyUpdate(pending.id, readUpdate()))) {
                reply("Clarification submitted.");
            }
            return;
        }
        pendingSpeech = null;
        if (["list sessions", "list jobs"].includes(plain)) {
            return reply(jobs.length ? jobs.slice(0, 5).map((job, index) =>
                "Session " + (index + 1) + ", " + label(job) + ", " + job.status).join(". ") : "There are no saved sessions.");
        }
        const current = jobs.find(job => job.id === activeJob);
        if (["status", "session status", "this session", "current session", "status of this session", "job status", "this job", "current job", "status of this job"].includes(plain)) {
            return reply(current ? label(current) + ". " + current.status + ", revision " + current.revision :
                "No session is open.");
        }
        const open = /^(?:open|switch to|resume|go to)\s+(.+)$/i.exec(phrases);
        if (open) {
            if (["this session", "current session", "the current session", "this job", "current job", "the current job"].includes(normalize(open[1]))) {
                return reply(current ? "You're on " + label(current) + "." : "No session is open.");
            }
            const matches = findJob(open[1]);
            if (matches.length === 1) {
                select(matches[0].id, true);
                return reply("Opened " + label(matches[0]) + ".");
            }
            return reply(matches.length ? "More than one session matches. Say its number from the list." :
                "I couldn't find that session. Say list sessions to hear the options.");
        }
        const start = /^start\s+(?:a\s+)?(website|(?:briefing\s+)?memo)\b[\s,:-]*(.*)$/i.exec(phrases);
        if (start) {
            select("", true);
            el("job-kind").value = /memo/i.test(start[1]) ? "memo" : "website";
            el("job-brief").value = start[2];
            el("job-brief").focus();
            if (!start[2]) return reply("Enter the session brief before starting.");
            pendingSpeech = {type: "start", view: selection};
            return reply("Brief drafted. Say confirm or press Start session.");
        }
        const clarify = /^(?:clarify|update this (?:job|session)|tell this (?:job|session))\b[\s,:-]*(.*)$/i.exec(phrases);
        if (clarify) {
            if (!current) return reply("Open a session before dictating an update.");
            if (!clarify[1]) return reply("Say clarify followed by the update.");
            el("job-update").value = clarify[1];
            el("job-update").focus();
            pendingSpeech = {type: "update", view: selection, id: activeJob};
            return reply("Clarification drafted for " + label(current) + ". Say confirm or press Apply update.");
        }
        return reply("Try switch to session two, list sessions, or clarify followed by an update.");
    }

    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (SpeechRecognition) {
        el("job-mic").hidden = el("job-voice-help").hidden = false;
        el("job-mic").onclick = () => {
            const recognition = new SpeechRecognition();
            recognition.lang = document.documentElement.lang || "en";
            const view = selection;
            recognition.onresult = event => {
                if (view !== selection) return voice("The selected session changed. Say the command again.");
                void command(event.results[0][0].transcript);
            };
            recognition.onerror = event => voice("Speech recognition could not complete · " + event.error);
            recognition.onend = () => { el("job-mic").disabled = false; };
            if ("speechSynthesis" in window) window.speechSynthesis.cancel();
            el("job-mic").disabled = true;
            voice("Listening…");
            try {
                recognition.start();
            } catch (error) {
                voice(error.message);
                el("job-mic").disabled = false;
            }
        };
    } else {
        voice("Speech recognition is unavailable in this browser.");
    }
    if (activeJob) {
        const restored = activeJob;
        activeJob = "";
        select(restored);
    }
    void poll();
})();
