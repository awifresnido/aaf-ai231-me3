import { useEffect, useRef, useState } from "react";

type Message = { id: number; role: "user" | "assistant"; text: string };
type Dialogue = { run_id: string; messages: Message[] };
type Job = { id: string; kind: string; status: string; title: string; revision: number };
type Corpus = { id: string; title: string; status: string };
type CorpusInventory = { corpora: Corpus[]; active_corpus: string | null };
type Recording = {
  recorder: MediaRecorder;
  stream: MediaStream;
  token: string;
  chunks: Blob[];
  timer: number;
  heartbeat: number;
  submitOnStop: boolean;
};

const MIME = "audio/webm";

async function json<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, { ...init, cache: "no-store" });
  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw new Error(error?.detail || "Dashboard service is unavailable.");
  }
  return response.json();
}

function recordingCommand(command: "begin" | "renew" | "release", token?: string) {
  return json<{ token: string }>("/api/conversation/recording", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ command, token }), keepalive: command === "release",
  });
}

function stopCapture(recording: Recording) {
  clearTimeout(recording.timer);
  if (recording.recorder.state !== "inactive") recording.recorder.stop();
  recording.stream.getTracks().forEach((track) => track.stop());
}

function discardCapture(recording: Recording) {
  clearInterval(recording.heartbeat);
  stopCapture(recording);
  void recordingCommand("release", recording.token).catch(() => {});
}

export default function Conversation() {
  const [dialogue, setDialogue] = useState<Dialogue | null>(null);
  const [live, setLive] = useState<boolean | null>(null);
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [jobError, setJobError] = useState(false);
  const [activeJob, setActiveJob] = useState<string | null>(null);
  const [corpusInventory, setCorpusInventory] = useState<CorpusInventory | null>(null);
  const [corpusError, setCorpusError] = useState("");
  const [switchingCorpus, setSwitchingCorpus] = useState(false);
  const [corpusRename, setCorpusRename] = useState("");
  const [editingCorpus, setEditingCorpus] = useState<string | null>(null);
  const corpusVersion = useRef(0);
  const [switching, setSwitching] = useState(false);
  const [switchError, setSwitchError] = useState("");
  const [renameDraft, setRenameDraft] = useState<{ id: string; title: string } | null>(null);
  const [renaming, setRenaming] = useState(false);
  const [deleteDraft, setDeleteDraft] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const selectionVersion = useRef(0);
  const [draft, setDraft] = useState("");
  const [mode, setMode] = useState<"idle" | "opening" | "recording" | "ready" | "sending">("idle");
  const [error, setError] = useState("");
  const active = useRef(true);
  const capture = useRef<Recording | null>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const following = useRef(true);
  const selectedTask = jobs?.find((job) => job.id === activeJob);
  const selectedCorpus = corpusInventory?.corpora.find((row) => row.id === corpusInventory.active_corpus);
  const micSupported = !!navigator.mediaDevices?.getUserMedia &&
    typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported(MIME);

  useEffect(() => {
    active.current = true;
    const refreshDialogue = async () => {
      try {
        const next = await json<Dialogue>("/api/conversation");
        if (active.current) {
          setDialogue(next);
          setLive(true);
        }
      } catch {
        if (active.current) setLive(false);
      }
    };
    const refreshJobs = async () => {
      const version = selectionVersion.current;
      try {
        const next = await json<{ jobs: Job[]; active_job: string | null }>("/api/report-jobs");
        if (active.current) {
          if (version === selectionVersion.current) {
            setJobs(next.jobs);
            setActiveJob(next.active_job);
          }
          setJobError(false);
        }
      } catch {
        if (active.current) setJobError(true);
      }
    };
    const refreshCorpora = async () => {
      const version = corpusVersion.current;
      try {
        const inventory = await json<CorpusInventory>("/api/corpora");
        if (active.current && version === corpusVersion.current) {
          setCorpusInventory(inventory);
          setCorpusError("");
        }
      } catch {
        if (active.current && version === corpusVersion.current) setCorpusError("Corpus service unavailable.");
      }
    };
    void refreshDialogue();
    void refreshJobs();
    void refreshCorpora();
    const dialogueTimer = window.setInterval(refreshDialogue, 900);
    const jobsTimer = window.setInterval(refreshJobs, 3000);
    const corpusTimer = window.setInterval(refreshCorpora, 3000);
    const abandon = () => {
      const current = capture.current;
      capture.current = null;
      if (current) {
        discardCapture(current);
        if (active.current) setMode("idle");
      }
    };
    window.addEventListener("pagehide", abandon);
    return () => {
      active.current = false;
      clearInterval(dialogueTimer);
      clearInterval(jobsTimer);
      clearInterval(corpusTimer);
      window.removeEventListener("pagehide", abandon);
      abandon();
    };
  }, []);

  useEffect(() => {
    if (scroll.current && following.current) scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [dialogue]);

  async function send(path: string, body: BodyInit, contentType: string, headers?: Record<string, string>) {
    setMode("sending");
    setError("");
    try {
      await json(path, { method: "POST", headers: { "Content-Type": contentType, ...headers }, body });
      following.current = true;
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not send the message.");
      return false;
    } finally {
      setMode("idle");
    }
  }

  async function switchJob(job: string) {
    selectionVersion.current++;
    setSwitching(true);
    setSwitchError("");
    try {
      const result = await json<{ active_job: string }>("/api/report-jobs/selection", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ job }),
      });
      selectionVersion.current++;
      setActiveJob(result.active_job);
    } catch (e) {
      setSwitchError(e instanceof Error ? e.message : "Could not switch sessions.");
    } finally {
      setSwitching(false);
    }
  }

  async function switchCorpus(corpus: string | null) {
    corpusVersion.current++;
    setSwitchingCorpus(true);
    setCorpusError("");
    try {
      const result = await json<{ active_corpus: string | null }>("/api/corpora/selection", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ corpus }),
      });
      corpusVersion.current++;
      setCorpusInventory((current) => current && { ...current, active_corpus: result.active_corpus });
      setEditingCorpus(null);
    } catch (e) {
      setCorpusError(e instanceof Error ? e.message : "Could not switch corpora.");
    } finally {
      setSwitchingCorpus(false);
    }
  }

  async function renameCorpus(id: string, title: string) {
    corpusVersion.current++;
    setSwitchingCorpus(true);
    setCorpusError("");
    try {
      const updated = await json<{ id: string; title: string }>("/api/corpora/rename", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ corpus: id, title: title.trim() }),
      });
      corpusVersion.current++;
      setCorpusInventory((current) => current && {
        ...current, corpora: current.corpora.map((row) => row.id === updated.id ? { ...row, title: updated.title } : row),
      });
      setEditingCorpus(null);
    } catch (e) {
      setCorpusError(e instanceof Error ? e.message : "Could not rename the corpus.");
    } finally {
      setSwitchingCorpus(false);
    }
  }

  async function deleteTask(id: string) {
    selectionVersion.current++;
    setDeleting(true);
    setSwitchError("");
    try {
      const result = await json<{ id: string; active_job: string | null }>(`/api/report-jobs/${id}/delete`, {
        method: "POST",
      });
      selectionVersion.current++;
      setJobs((current) => current?.filter((row) => row.id !== result.id) ?? null);
      setActiveJob(result.active_job);
      setDeleteDraft(null);
    } catch (e) {
      setSwitchError(e instanceof Error ? e.message : "Could not delete the session.");
    } finally {
      setDeleting(false);
    }
  }

  async function renameTask(id: string, title: string) {
    setRenaming(true);
    setSwitchError("");
    selectionVersion.current++;
    try {
      const updated = await json<{ id: string; title: string }>(`/api/report-jobs/${id}/rename`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title: title.trim() }),
      });
      selectionVersion.current++;
      setJobs((current) => current?.map((job) => job.id === updated.id ? { ...job, title: updated.title } : job) ?? null);
      setRenameDraft(null);
    } catch (e) {
      setSwitchError(e instanceof Error ? e.message : "Could not rename the session.");
    } finally {
      setRenaming(false);
    }
  }

  function submitRecording(current: Recording) {
    capture.current = null;
    clearInterval(current.heartbeat);
    if (!current.chunks.length) {
      discardCapture(current);
      setError("No microphone audio was captured.");
      setMode("idle");
      return;
    }
    const audio = new Blob(current.chunks, { type: MIME });
    void send("/api/conversation/audio", audio, MIME, { "X-Recording-Lease": current.token })
      .finally(() => recordingCommand("release", current.token).catch(() => {}));
  }

  function finishRecording(submit: boolean) {
    const current = capture.current;
    if (!current) return;
    if (!submit) {
      capture.current = null;
      discardCapture(current);
      setMode("idle");
      return;
    }
    setMode("sending");
    current.submitOnStop = true;
    if (current.recorder.state === "inactive") submitRecording(current);
    else stopCapture(current);
  }

  async function startRecording() {
    setMode("opening");
    setError("");
    let stream: MediaStream | undefined;
    let token: string | undefined;
    try {
      token = (await recordingCommand("begin")).token;
      if (!active.current) {
        void recordingCommand("release", token).catch(() => {});
        return;
      }
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true } });
      if (!active.current) {
        stream.getTracks().forEach((track) => track.stop());
        void recordingCommand("release", token).catch(() => {});
        return;
      }
      await recordingCommand("renew", token);
      if (!active.current) {
        stream.getTracks().forEach((track) => track.stop());
        void recordingCommand("release", token).catch(() => {});
        return;
      }
      const recorder = new MediaRecorder(stream, { mimeType: MIME, audioBitsPerSecond: 32000 });
      const current: Recording = { recorder, stream, token, chunks: [], timer: 0, heartbeat: 0, submitOnStop: false };
      recorder.ondataavailable = (event) => { if (event.data.size) current.chunks.push(event.data); };
      recorder.onerror = () => {
        if (capture.current !== current) return;
        finishRecording(false);
        setError("Microphone recording failed.");
      };
      recorder.onstop = () => {
        if (capture.current !== current) return;
        stopCapture(current);
        if (current.submitOnStop) submitRecording(current);
        else setMode("ready");
      };
      recorder.start();
      capture.current = current;
      current.timer = window.setTimeout(() => stopCapture(current), 300_000);
      current.heartbeat = window.setInterval(() => {
        void recordingCommand("renew", current.token).catch(() => {
          if (capture.current !== current || current.submitOnStop) return;
          finishRecording(false);
          setError("The Speak connection was lost. Start a new recording.");
        });
      }, 10_000);
      setMode("recording");
    } catch (e) {
      stream?.getTracks().forEach((track) => track.stop());
      if (token) void recordingCommand("release", token).catch(() => {});
      setError(e instanceof Error ? e.message : "Could not start the microphone.");
      setMode("idle");
    }
  }

  return (
    <section className="panel conversation" aria-labelledby="conversation-title">
      <div className="conversation-head">
        <h2 id="conversation-title">Live conversation</h2>
        <span className={"conversation-status" + (live ? " connected" : "")}>
          {live === null ? "Connecting…" : live ? "Live" : "Voice offline"}
        </span>
      </div>
      <div className="conversation-grid">
        <div className="dialogue">
          <div className="dialogue-scroll" ref={scroll} tabIndex={0} role="log" aria-label="Conversation messages"
            onScroll={({ currentTarget: el }) => { following.current = el.scrollHeight - el.scrollTop - el.clientHeight < 48; }}>
            {dialogue?.messages.length ? dialogue.messages.map((message) => (
              <article className={"chat-message " + message.role} key={dialogue.run_id + message.id}>
                <strong>{message.role === "user" ? "You" : "Fonsi"}</strong>
                <p>{message.text}</p>
              </article>
            )) : <p className="muted empty-dialogue">{live ? "Start a conversation with Fonsi." : "Waiting for the voice worker."}</p>}
          </div>
          <form className="chat-composer" onSubmit={async (event) => {
            event.preventDefault();
            if (!draft.trim() || mode !== "idle") return;
            if (await send("/api/conversation/message", JSON.stringify({ text: draft.trim() }), "application/json")) setDraft("");
          }}>
            <textarea aria-label="Message Fonsi" placeholder="Message Fonsi" value={draft} maxLength={12000}
              onChange={(event) => setDraft(event.target.value)} rows={2} disabled={mode !== "idle"} />
            <div className="composer-actions">
              {mode === "recording" || mode === "ready" ? <>
                <button type="button" className="btn" onClick={() => finishRecording(false)}>Cancel</button>
                <button type="button" className="btn stop-recording" onClick={() => finishRecording(true)}>Stop &amp; send</button>
              </> : <>
                <button type="button" className="btn speak-button" disabled={!micSupported || !live || mode !== "idle"}
                  onClick={() => void startRecording()}>Speak</button>
                <button className="btn send-button" disabled={!live || mode !== "idle" || !draft.trim()}>Send</button>
              </>}
            </div>
          </form>
          <div className="composer-status" role="status">
            {error || (mode === "recording" ? "Recording · pauses are included · 5-minute limit" :
              mode === "ready" ? "Recording stopped. Choose Stop & send to submit it." :
              mode === "opening" ? "Opening microphone…" : mode === "sending" ? "Sending…" :
              micSupported ? "Speak, then choose Stop & send when you’re done." : "Microphone recording requires WebM support.")}
          </div>
        </div>
        <aside className="chat-jobs" aria-labelledby="chat-jobs-title">
          <h3 id="chat-jobs-title">Saved sessions</h3>
          {jobError && <p className="muted">Session service unavailable.</p>}
          {!jobError && jobs?.length === 0 && <p className="muted">No saved sessions yet.</p>}
          {!jobError && jobs === null && <p className="muted">Loading sessions…</p>}
          {switchError && <p role="alert">{switchError}</p>}
          {jobs?.length ? <p className="job-selection-note" role="status">
            {selectedTask?.title || "No session selected"}
          </p> : null}
          {selectedTask && (renameDraft && renameDraft.id === selectedTask.id ? (
            <form className="task-rename" onSubmit={(event) => {
              event.preventDefault();
              if (!renaming && renameDraft.title.trim()) void renameTask(renameDraft.id, renameDraft.title);
            }}>
              <input aria-label="Session name" value={renameDraft.title} maxLength={140} disabled={renaming}
                onChange={(event) => setRenameDraft({ id: renameDraft.id, title: event.target.value })} />
              <button className="btn" disabled={renaming || !renameDraft.title.trim()}>Save name</button>
              <button type="button" className="btn" disabled={renaming} onClick={() => setRenameDraft(null)}>Cancel</button>
            </form>
          ) : deleteDraft === selectedTask.id ? (
            <div className="task-rename">
              <p>Delete {selectedTask.title} from saved sessions?</p>
              <button type="button" className="btn task-delete" disabled={deleting}
                onClick={() => void deleteTask(selectedTask.id)}>Confirm delete</button>
              <button type="button" className="btn" disabled={deleting} onClick={() => setDeleteDraft(null)}>Cancel</button>
            </div>
          ) : (
            <div className="saved-item-actions">
              <button type="button" className="btn" disabled={renaming || deleting}
                onClick={() => setRenameDraft({ id: selectedTask.id, title: selectedTask.title })}>Rename session</button>
              <button type="button" className="btn task-delete" disabled={deleting || selectedTask.status === "running"}
                title={selectedTask.status === "running" ? "Wait for this session to finish before deleting it." : undefined}
                onClick={() => setDeleteDraft(selectedTask.id)}>Delete session</button>
            </div>
          ))}
          <ul>{jobs?.map((job, index) => (
            <li key={job.id}>
              <button type="button" className="job-select" aria-pressed={job.id === activeJob}
                disabled={switching || deleting} onClick={() => { setDeleteDraft(null); void switchJob(job.id); }}>
                <strong>{index + 1}. {job.title || job.kind}</strong>
                <span>{job.kind} · {job.status.replace(/_/g, " ")} · v{job.revision}</span>
                {job.id === activeJob && <span className="job-selection-label">Active session</span>}
              </button>
            </li>
          ))}</ul>
          <section className="chat-corpora" aria-labelledby="chat-corpora-title">
            <h3 id="chat-corpora-title">Corpora</h3>
            {corpusError && <p className="muted" role="status">{corpusError}</p>}
            {!corpusError && corpusInventory === null && <p className="muted">Loading corpora…</p>}
            {corpusInventory?.corpora.length === 0 && <p className="muted">No searchable corpora.</p>}
            <ul>{corpusInventory?.corpora.map((corpus) => (
              <li key={corpus.id}>
                <button type="button" className="job-select" aria-pressed={corpus.id === corpusInventory.active_corpus}
                  disabled={switchingCorpus} onClick={() => void switchCorpus(corpus.id)}>
                  <strong>{corpus.title}</strong>
                  <span>{corpus.id === corpusInventory.active_corpus ? "Active corpus" : corpus.status}</span>
                </button>
              </li>
            ))}</ul>
            {selectedCorpus && (editingCorpus === selectedCorpus.id ? (
              <form className="task-rename corpus-rename" onSubmit={(event) => {
                event.preventDefault();
                if (!switchingCorpus && corpusRename.trim()) void renameCorpus(selectedCorpus.id, corpusRename);
              }}>
                <input aria-label="Corpus name" value={corpusRename} maxLength={140} disabled={switchingCorpus}
                  onChange={(event) => setCorpusRename(event.target.value)} />
                <button className="btn" disabled={switchingCorpus || !corpusRename.trim()}>Save name</button>
                <button type="button" className="btn" disabled={switchingCorpus} onClick={() => setEditingCorpus(null)}>Cancel</button>
              </form>
            ) : (
              <div className="saved-item-actions corpus-rename">
                <button type="button" className="btn" disabled={switchingCorpus}
                  onClick={() => { setCorpusRename(selectedCorpus.title); setEditingCorpus(selectedCorpus.id); }}>Rename corpus</button>
                <button type="button" className="btn" disabled={switchingCorpus}
                  onClick={() => void switchCorpus(null)}>Clear selection</button>
              </div>
            ))}
          </section>
        </aside>
      </div>
    </section>
  );
}
