# OpenMic API handoff for Jose

Base URL defaults to `http://127.0.0.1:8000`. React remains an independent application; no React files were created or modified. Use `/api` JSON endpoints, not `/dev` HTML fragments. Live schema: `/openapi.json`; interactive reference: `/docs`. Checked-in `docs/openapi.json` is exported from the actual app factory.

## Upload and polling

1. POST `/api/songs` with `FormData`: `file` is a WAV; optional `title` is 1–200 characters. Let the browser set multipart Content-Type/boundary. Rights acknowledgement is a console policy; the REST API does not verify copyright ownership.
2. A 202 response contains `{song, job}` and Location `/api/jobs/<job.id>`. Keep both IDs; duplicate filenames create different songs.
3. Poll `/api/jobs/<id>` roughly once per second while queued/running. Show the returned `stage`: queued, separating, transcribing, finalizing, completed or failed. No numeric progress estimate exists. Stop polling on completed/failed; GET the song to refresh its URLs.
4. Ready songs expose relative `artifacts` URLs. Resolve them against the API base URL, not the React host. Use the currently playing stem as the lyric clock, vocals as the default editing preview, lyrics as JSON and metadata for diagnostics.

```js
const base = 'http://127.0.0.1:8000';
const form = new FormData();
form.append('file', file);
form.append('title', title);
const response = await fetch(`${base}/api/songs`, { method: 'POST', body: form });
const result = await response.json();
if (!response.ok) throw new Error(result.error.message);
const jobUrl = new URL(`/api/jobs/${result.job.id}`, base);
// Poll jobUrl until terminal; handle fetch errors and unmount cancellation.
```

Song fields: `id`, `title`, `original_filename`, `status`, `duration_seconds`, `current_job_id`, UTC `created_at`/`updated_at`, `lyrics_revision`, nullable `artifacts`. Job fields additionally include `song_id`, `attempt`, `started_at`, `finished_at`, `heartbeat_at`, `stage_timings` (seconds), nullable safe `error`. Queued jobs have null start/finish. Human labels are always title/filename, never UUID directory names.

GET `/api/songs?limit=50&offset=0` returns `{items,total}`, newest first, limit 1–200. GET `/api/songs/<id>` fetches one. POST `.../retry` only accepts failed songs and returns a fresh 202 job/Location; concurrent retry returns 409. DELETE `.../<id>` returns 204 for terminal songs and 409 while queued/processing. There is no cancellation.

## Playback and lyrics

Use `<audio src={new URL(song.artifacts.instrumental, base)} controls />`. WAV endpoints support byte Range (206; invalid range 416). Derive highlights from `audio.currentTime`, update on seeking/pause/metadata/ratechange and animation frames during play. Word intervals are start-inclusive/end-exclusive; do not highlight words during gaps. Render text as escaped text nodes, never HTML. Empty segments means no lyrics detected; line-only segments have no word highlights. Preserve gaps between segments.

Lyric times are finite **seconds**, relative to the instrumental beginning:

```json
{"duration":12.5,"language":"en","revision":1,"segments":[{"id":1,"start":2,"end":3,"text":"Hello","words":[{"start":2,"end":3,"text":"Hello","probability":0.98}]}]}
```

PUT `/api/songs/<id>/lyrics` sends the entire document including its current revision. Success returns the authoritative document with revision incremented. The duration must equal canonical audio duration. IDs must be unique integers, segments/words ordered, words contained in segments, start <= end. Nonempty word text must normalize to the line text. Text/document bounds are validated server-side. Lyrics responses use `Cache-Control: no-store`; GET is also the downloadable current JSON, so no divergent export exists.

For line text replacement, send `words: []` for that segment to discard obsolete alignment. For aligned word edits, update word text/times and the segment text consistently; changed word recognition confidence becomes null. Use null for manual words. Timing cannot be inferred from a new line automatically.

Stale revision: 409 with `error.details.current_revision`. Keep unsaved edits and ask the user to reload/reconcile; do not silently overwrite. Never mutate raw transcript or metadata. Player can refresh lyrics after save without changing currentTime.

## Errors, readiness and origins

Errors use `{"error":{"code":"STABLE_CODE","message":"Readable explanation","details":{}}}`. Common statuses: 404 unknown resource, 422 validation/UUID/timing, 415 invalid WAV, 413 size, 409 state/revision/artifacts, 503 unavailable. Job failures are terminal status with error codes PIPELINE_FAILED, JOB_TIMEOUT or WORKER_INTERRUPTED; safe messages have no private filesystem paths.

GET `/api/health` returns 200 when worker heartbeat is fresh and cached prerequisites ready, otherwise 503. `runtime.mode` explicitly identifies fake mode; do not present fake results as GPU inference. Runtime readiness is not a guarantee of future free GPU memory.

Set `OPENMIC_CORS_ORIGINS=http://localhost:5173` (or your exact origin) on the backend. Defaults permit no cross-origin fetch. Credentials are disabled; this single trusted local instance has no login. Unsafe browser requests from unconfigured origins are rejected. Same-origin console forms use CSRF cookie/header; React uses the REST API and explicit allowed Origin. Before public use, authentication and per-user authorization/storage scoping must be implemented; the local service's explicit owner is `local`.


### Phrase editing

The developer editor calls segments “phrases”; the API shape remains unchanged. Send the complete edited document through the existing revision-checked PUT. Splits allocate a new unique ID, while retained phrases keep their IDs. Display numbers are independent of IDs. Splitting, merging and moving words preserve word timestamps and derive phrase text from the resulting words. Existing overlapping transcripts can be loaded, but structural edits must not introduce ambiguous phrase overlaps. Recognition confidence follows unchanged text/timestamp matches across phrase moves; edited, newly inserted or retimed words have null confidence.

Editor previews default to isolated vocals and offer instrumental playback. Seek to the selected interval's absolute start and stop at its end; do not interpret timer ticks as audio time. Editing, changing the source, reloading, and starting another preview interrupt the prior preview. Loading and play failures must leave the draft intact. Local undo history stores segment snapshots without rolling back server revisions.
