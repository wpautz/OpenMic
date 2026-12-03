# OpenMic command line

Run `./openmic` from the repository, or use its absolute path from any directory. It uses the existing `.venv`; run `bash scripts/setup.sh --install` first on a new checkout. You can also use `.venv/bin/python -m app.cli`. No new dependencies are required.

The CLI talks to the same HTTP API as the web console. Start the API and worker with `bash scripts/run-dev.sh start`. The CLI does not launch inference, start services, or manage GPU ownership itself.

## Quick start

```bash
./openmic --help
./openmic health
./openmic songs create --help
./openmic songs create test/Vienna.wav --title 'Vienna'
./openmic songs list
./openmic jobs wait JOB_ID
./openmic songs show SONG_ID
./openmic download SONG_ID instrumental ./karaoke.wav
```

Replace SONG_ID and JOB_ID with full IDs returned by the service. Upload requires an existing WAV file. Generation separates instrumental and vocal tracks and transcribes timed lyrics; OpenMic does not compose new music or write original lyrics from a prompt. Process audio you have permission to use. Real inference uses the existing GPU pipeline and requires its usual available-GPU setup.

Use `songs create FILE --wait` to upload and wait in one command. Without `--wait`, upload returns the song and job immediately. A wait timeout or Ctrl-C stops the client; the server job continues. If the connection drops during upload, inspect the library before uploading again: repeated uploads create separate songs.

## Commands

- `health`: check readiness; an unavailable worker/runtime returns a failure with readiness details in JSON mode.
- `songs create FILE [--title TITLE] [--wait]`: upload and queue karaoke generation.
- `songs list [--limit 1..200] [--offset N]`: list one page of the library; default page size 50.
- `songs show SONG_ID`: show song state and artifact links.
- `songs retry SONG_ID`: queue a new attempt for a failed song.
- `songs delete SONG_ID --yes`: permanently delete a terminal song and its files. Active songs cannot be deleted.
- `jobs show JOB_ID`: inspect status, stage, timing and generation errors. Successfully inspecting a failed job returns exit 0; inspect its status.
- `jobs wait JOB_ID`: poll until completed or failed; failure returns a nonzero exit code.
- `lyrics get SONG_ID`: print the authoritative lyrics JSON, including current revision.
- `lyrics set SONG_ID FILE`: validate and save an edited timed-lyrics document through the API.
- `download SONG_ID {instrumental,vocals,lyrics,metadata} OUTPUT`: stream an artifact to a new local file; never overwrite an existing file.

Every command and command group accepts `-h` / `--help`. Global options can appear before or after the command:

- `--json`: emit one JSON document on stdout. Human output is the default; lyrics always print as JSON.
- `--url URL`: API base URL, default `OPENMIC_URL` or `http://127.0.0.1:8000`. The CLI reads exported variables, not `.env`. It bypasses environment HTTP proxies for local service requests.
- `--request-timeout SECONDS`: HTTP request timeout, default 60 seconds.

Both waiting commands accept `--wait-timeout SECONDS` (default 900) and `--interval SECONDS` (default 2). Time values must be finite and positive. Wait timeout bounds polling, not the preceding upload. Request timeout is an HTTP network timeout, not a generation deadline.

## Edit lyrics

```bash
./openmic lyrics get SONG_ID > lyrics.json
# Edit text and timings in lyrics.json using your editor.
./openmic lyrics set SONG_ID lyrics.json
```

Keep the fetched `revision` unchanged in your edited document. The server increments it after saving. On `REVISION_CONFLICT`, fetch current lyrics to a separate file and reconcile your edits before saving again. Keep a copy of your edits. Segment text must agree with word text; update words as well when editing a segment with word timings. Full timing validation follows the API schema in `docs/openapi.json`.

## Agent contract and maintenance

```bash
./openmic songs create /path/to/source.wav --title 'My Song' --json
./openmic jobs wait JOB_ID --json
./openmic download SONG_ID lyrics ./lyrics.json --json
```

Successful JSON output preserves API response fields. Creation/retry returns `song` and `job`; creation with `--wait` returns the completed job. List output contains `items` and `total`. Download returns `saved`, `artifact`, and `song_id`. Delete returns `deleted`. Agents should store IDs and inspect status rather than parse human text. Job statuses are `queued`, `processing`, `completed`, and `failed`; song completion is `ready`.

Exit codes: 0 for success, 1 for service/file/generation errors, 2 for invalid command arguments, 130 for interruption. With `--json`, errors have the shape `{"error":{"code":"…","message":"…","details":{}}}`; `details` is optional. Usage diagnostics can also appear on stderr. Failed waits include the job under `error.details.job`; readiness failures include worker/runtime details. Scripts should check the exit code before using a result. Error messages are intended for people; branch on error codes instead.

The implementation is `app/cli.py`; keep workflow behavior in the existing API and worker. Extend the parser, API calls, this guide, and `tests/test_cli.py` together when commands change. Preserve command names, response fields and exit meanings where possible. Tests use an HTTP mock transport and temporary files, so CLI validation does not run inference or alter the live library:

```bash
.venv/bin/python -m pytest -q tests/test_cli.py
```

## Hermes karaoke tools

The companion `project-angel-openmic` Hermes plugin invokes this CLI in JSON mode.
Its tool is available only at The Barrel Room (`bar`) in the agent's Location.
It supports preparation, progress, artifact downloads and timed-lyrics edits, without
deletion or playback controls. Jobs continue after the agent leaves. The shared
OpenMic library is unchanged; location gating applies to the Hermes plugin, not this
CLI or the trusted local API. See the plugin README for installation and the optional
Angel-Brain scheduler adapter.
