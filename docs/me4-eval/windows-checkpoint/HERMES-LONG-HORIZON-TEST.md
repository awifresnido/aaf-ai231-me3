# Hermes handoff for long-horizon task testing

Test the `long-horizon-task` branch, based on memory-layer checkpoint
`33c1a7d`. Start with an isolated demo instance and a separate job-state
directory. Leave the existing voice route, production demo service, and Orin
evidence service available while testing. Report evidence and failures before
changing deployment or code.

## Start and verify

1. Run `python -B -m unittest -v test_me4_jobs`. It uses synthetic evidence,
   a fixture model, and loopback HTTP. Run it from the branch directory.
2. On the Pi, use the existing ME4 demo virtualenv and pilot adapter import
   path. Load OpenRouter credentials through the existing credential setup
   without printing them. Confirm the pilot database path and record the
   actual model and routing configuration.
3. Launch a second instance using an unused loopback port and a fresh
   `ME4_JOB_ROOT`. Example, with paths and port confirmed locally:

   ```bash
   export PYTHONPATH="$HOME/me4-ai221-pilot.qn5sot"
   export ME4_JOB_PILOT_DB="$PYTHONPATH/pilot.db"
   export ME4_JOB_ROOT="$HOME/me4-jobs-rehearsal"
   export ME4_DEMO_PORT=18144
   "$HOME/me4-demo/venv/bin/python" me4_demo_server.py
   ```

4. Open the isolated instance through an SSH tunnel. Confirm the ordinary
   document Q&A path and the Report jobs panel are reachable. Use a dedicated
   online bundle or the AI-221 pilot checkbox. Use fixture data for destructive
   failure simulation.

## End-to-end scenario

1. Select Website and start with: "Create a website showcasing the report,
   its context, methodology, results and discussion."
2. During generation, submit "Use Filipino for the summary. Keep the rest
   of the site in English." Submit "Write for policymakers and add a
   source-backed chart using comparable report values." Check that each
   update increments the revision and that an older result cannot publish
   after the update has been saved.
3. Open the preview. Verify the requested sections, Filipino summary, major
   factual claims, units, source IDs, chart labels, and chart values against
   the report itself. Record the artifact URL and the time to preview.
4. Choose a real report value used by the site and note its verified report
   page ID. Enter the field label, original value, replacement, and source
   in the correction form with a short explanation. Check that the new
   artifact attributes the correction and removes superseded uses from the
   chart, results, discussion, and summary where applicable. Check that the
   prior preview remains readable while the revision runs.
5. Reload or reconnect the browser. Restart the isolated worker during a
   later revision and confirm the job resumes. Reopen the old immutable
   artifact and current preview separately.
6. Start a Briefing memo job on the same source. Verify the summary,
   context, results, recommendations, and citations.
7. Exercise a deliberately invalid correction, a provider failure in a
   fixture, and retry of a blocked job. Record expected and observed behavior.

## API details

- `POST /jobs` with `kind`, `collection`, and `objective`.
  Kinds are `website` and `memo`.
- `GET /jobs/<id>?after=<event-sequence>` for a status and activity page.
- `POST /jobs/<id>/updates` with `text` and optional `correction` containing
  `label`, `old`, `new`, and `source`. A correction must reference the
  original report value even when revising an earlier correction.
- `POST /jobs/<id>/retry` for a blocked job.
- `GET /jobs/<id>/preview` resolves the current verified artifact.

## Scope and known limits

The runner uses a local text snapshot and BM25. It does not fetch Orin image
assets, install an Orin publisher, or use LightRAG in the job path. Chart
verification checks source IDs and literal values; manually verify label,
unit, and interpretation. Chart detection is keyword-based and this build
supports simple nonnegative decimal bar values. Free-text steering is
persisted as ordered guidance; structured corrections use the dedicated
form. The context guard uses a UTF-8 byte ceiling and bounded event
references with the original events on disk. It does not perform model-based
compaction or automatically split an oversize step. One background worker
runs on the job database host. Voice traffic is outside this runner's limiter.

Report the branch and commit, test environment, pilot route, time to first
preview, time from steering to publication, voice responsiveness with a job
active, worker restart outcome, and any source or model-format failures.
Include job IDs, event sequences, and artifact versions when filing a failure.

## Saved jobs and voice switching

On a build containing the job switcher, create a website and a memo. Verify
that both appear in Saved report jobs while one worker processes them in
order. Switch during a running step and check that each job retains its
revision, activity, and preview. Type an unsaved clarification, switch away,
and return. The draft should be restored for that job during the page session.

In a browser that provides speech recognition, press Speak and say “List
jobs,” “Switch to the website job,” “This job,” then “Open job two.” If a
title is ambiguous, the bot should ask for the job number. The microphone is
push-to-talk. Browser commands act on the browser's selected job. Follow the
browser's permission prompt and verify the actual speech recognizer and
spoken reply on the intended demo browser.

The native Pi voice router is maintained outside this branch. The branch
provides an opt-in transcript bridge for it. During an isolated rehearsal,
make `me4_voice_jobs.py` importable by the voice process and set
`ME4_VOICE_JOB_PORT` to the isolated demo port. In the voice router's
final-user-text path, before ordinary classification, import and call
`route_voice_job(text)`. For example, in the inspected
`orchestration.py` router, after the existing empty-text guard:

```python
from me4_voice_jobs import route_voice_job

reply = await route_voice_job(text)
if reply is not None:
    await self._speak(reply)
    return
```

Keep the import at module scope when installing the hook. With the setting
unset, the hook leaves ordinary voice routing alone. Verify this with an
ordinary document question, then test “List jobs,” “Switch to job two,” and
“This job” through the microphone. The Pi voice client keeps its own durable
selection in SQLite. It can open jobs created from the browser without
changing the selected job in an open browser tab. Native voice switching
does not create jobs or submit clarifications. Browser voice controls can do
both with confirmation.
