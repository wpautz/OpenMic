# OpenMic

Private local karaoke backend and dark magenta developer console. One trusted owner, one API process, one persistent worker; no authentication. Jose's separate React frontend is untouched. The original `openmic-test.sh`, AI environment, private songs, caches and prototype output are preserved.

## Team collaboration

New to GitHub? Follow the [beginner collaboration guide](docs/github-beginners-guide.md) for cloning, branches, commits, pull requests and reviews.

## Start

```bash
cd ~/ai/openmic
source .venv/bin/activate
bash scripts/setup.sh --check
bash scripts/run-dev.sh
```

Open http://127.0.0.1:8000/dev and http://127.0.0.1:8000/docs.

Manage the application from any terminal:

```bash
bash scripts/run-dev.sh start    # start in the background
bash scripts/run-dev.sh restart  # stop the existing instance, then start fresh
bash scripts/run-dev.sh stop     # shut down API, worker and inference children
bash scripts/run-dev.sh status   # show whether it is running and API readiness
```

No arguments (or `run`) starts with a foreground controller; Ctrl-C shuts down its application. `start` and `restart` return to the prompt after startup, so use `stop` to shut down those instances. Repeating `start` preserves an existing instance and points to `restart`/`stop` explicitly. Logs are written to `openmic.log` in the configured data directory. `runtime.json` records supervisor/child process identities; do not delete lock files to stop the app.

Restart always waits for the old processes and inference children to exit before launching replacements. It sends graceful termination, with bounded kill fallback for an unresponsive **verified OpenMic** process. A processing job interrupted by shutdown is retryable; queued jobs, completed songs and saved lyrics remain persisted. Only matching OpenMic commands from this repository and data directory are managed, with Linux PID start-time checks to guard against PID reuse. A listener belonging to another service is never killed. Control and supervisor locks serialize lifecycle commands and prevent duplicate supervisors. The original shell-launched instance can be discovered and stopped, so existing users do not need to find PIDs manually.

Shutdown never cancels or restarts unrelated services. Stop the app before resuming unrelated GPU workloads. For standalone inference, the owner must make the GPU available manually before processing. An explicitly configured GPU provider can coordinate access with an external scheduler.

For a laptop: `ssh -L 8000:127.0.0.1:8000 will@crusader1` (requires SSH hostname resolution), then visit the same local URL. No firewall/reverse proxy changes needed.

The launcher optionally sources `.env` (trusted shell syntax). Copy `.env.example` if needed. Other commands take exported environment variables. All relative application paths resolve against this repository, not the working directory.

## Command line interface

Use `./openmic --help` to manage songs, generation jobs, lyrics, and downloads through the API:

```bash
./openmic health
./openmic songs create test/Vienna.wav --title 'Vienna' --wait
./openmic songs list --json
```

Every command has `--help`; `--json` provides structured output for scripts and future AI agents. See the [CLI guide](docs/cli.md) for commands, lyric editing, errors, and the agent contract.

## Setup and preserved dependencies

The working baseline is frozen in `requirements-ai.lock.txt`; `requirements.lock.txt` remains unchanged. `requirements-environment.lock.txt` records the complete environment after adding web/test dependencies. Python is 3.13.5. AI baseline: torch/torchaudio 2.6.0+cu124, NumPy 2.2.6, Demucs 4.0.1, faster-whisper 1.1.1, CTranslate2 4.6.0, PyAV 14.2.0, SoundFile 0.14.0, requests 2.34.2, cuBLAS 12.4.5.8 and cuDNN 9.1.0.70.

Web/test additions: FastAPI 0.115.12, Starlette 0.46.2, Uvicorn 0.34.2, python-multipart 0.0.20, Pydantic 2.14.4, pydantic-core 2.50.5, annotated-types 0.8.0, typing-inspection 0.4.5, pytest 8.3.5, pluggy 1.7.0, iniconfig 2.3.1, HTTPX 0.28.1 and httpcore 1.0.9. Existing Jinja2 3.1.6 is reused. Installation was dry-run resolved with the AI freeze as constraints; existing AI versions did not change. `pip check` passes.

Explicit setup only:

```bash
bash scripts/setup.sh --install          # dry-run then install constrained app deps
bash scripts/setup.sh --download-models  # explicit network/model setup
bash scripts/setup.sh --check            # no downloads; nonzero if unavailable
```

For rebuilding the venv, install torch and torchaudio first from `https://download.pytorch.org/whl/cu124`, then install `requirements-ai.lock.txt` and `requirements-app.txt`. Do not replace baseline versions with older Python-incompatible pins. Host ffmpeg/ffprobe are prerequisites; setup never installs system packages or drivers.

Demucs expects `models/demucs/hub/checkpoints/955717e8-8726e21a.th`; its SHA256 is verified against the official filename hash prefix. Whisper expects `models/whisper/large-v3/{model.bin,config.json,tokenizer.json,vocabulary.json,preprocessor_config.json}`. Ordinary inference is offline, preflight-gated and uses fixed models. No global checkpoint deserialization exception is enabled. NVIDIA wheel library directories are passed to inference children through `LD_LIBRARY_PATH`; no global linker changes.

HTMX 2.0.4 is bundled with its zero-clause BSD license. Source: `https://unpkg.com/htmx.org@2.0.4/dist/htmx.min.js`; SHA256 `e209dda5c8235479f3166defc7750e1dbcd5a5c1808b7792fc2e6733768fb447`. No CDN assets are requested at runtime.

## Configuration

See `.env.example`. Defaults: data `data/`, models `models/`, DB `data/openmic.sqlite3`, dev routes enabled, host `127.0.0.1`, port `8000`, no cross-origin access, max upload 104857600 bytes, max duration 900 seconds, job deadline 600 seconds, device `cuda`, worker poll 1 second and worker lease/readiness freshness 30 seconds. Numeric limits must be positive. There is no CPU fallback. `OPENMIC_PIPELINE=fake` explicitly selects a visibly labeled no-AI pipeline for development; it copies source audio to both stems and returns empty lyrics. Never represent fake output as separation.

React origins can be set explicitly: `OPENMIC_CORS_ORIGINS=http://localhost:5173`. No wildcard or credentialed CORS. Host checks restrict the local instance to configured host and loopback names. State-changing browser requests validate Origin; HTML mutations also require a same-site CSRF cookie/header. CORS and the rights acknowledgement are not authentication or ownership verification.

## Optional GPU scheduling

OpenMic runs standalone by default; no scheduler configuration is needed. For a shared GPU, a separately installed adapter can coordinate access through the generic `openmic.gpu_providers` Python entry point. Set `OPENMIC_GPU_PROVIDER` to the adapter name to enable it. OpenMic waits for access, holds one grant across separation and transcription, and returns it after inference processes stop. Configured integrations never silently fall back to standalone operation.

See [GPU provider setup and adapter contract](docs/gpu-providers.md) for configuration, lifecycle requirements, errors, and recovery. Agent plugins and scheduler-specific model switching remain separate projects.

## Storage, worker and recovery

SQLite schema version 1 uses WAL, foreign keys, busy timeouts, parameterized queries and short transactions. A lifetime `flock` enforces one worker for a data directory; `BEGIN IMMEDIATE` claims the oldest queued job atomically. No HTTP background tasks run inference. Worker heartbeats continue during child inference. Readiness is cached from worker startup and heartbeat freshness; preflight also runs before each real job. Restart the worker after fixing runtime prerequisites.

Uploads stream to generated UUID directories, enforce byte/disk limits and validate actual WAV content with bounded ffprobe plus a full ffmpeg decode. Supported: one audio stream, mono/stereo, 8–192 kHz, nonzero duration up to the configured limit. Multipart bodies are bounded to the file limit plus 64 KiB overhead before parsing; file streaming separately enforces the exact limit. Files are never used as command syntax or arbitrary paths. Upload validation is offloaded from the API event loop. Large multipart uploads may spool to the OS temporary directory; configure a suitable TMPDIR and reverse-proxy request limit before public use.

Each song owns `source.wav` and private `attempt-<job UUID>/` generations. Inference children run sequentially in process groups. A durable child PID/start-time marker allows the next worker, after exclusive lock acquisition, to terminate surviving children before failing abandoned jobs as WORKER_INTERRUPTED. Children have bounded TERM/KILL cleanup. Do not manually delete worker state while inference is live. The lease does not reclaim jobs during slow inference.

Stems, original machine transcript, lyric export and metadata are validated/flushed before one transactional generation pointer publishes ready state. Partial attempts remain private. Failed attempt logs are local `data/songs/<id>/attempt-<job>/private.log`, never REST responses. The authoritative editable lyrics are SQLite JSON; GET/download use that same revision. Attempt `lyrics.json` is the initial machine export, not the authoritative edited download. Raw transcript is never changed by edits.

At API/worker startup, incomplete deletes resume. Deletion first marks a terminal song hidden, removes only its managed directory, then removes rows; a crash between steps is recoverable. `.uploading` markers use per-upload locks; unlocked unregistered uploads are removed at startup without racing active uploads. Unknown/unmarked directories and failed attempts are retained for manual review, never broadly swept. Repeated uploads create distinct songs; deduplication and retention automation are deferred.

Timings use monotonic wall clocks. Lyrics retain instrumental gaps. Validation permits at most 50 ms final-bound rounding; the pipeline clamps <=50 ms model end overruns and records repairs, preserving raw data. Other invalid timing fails processing. No timing shifts, confidence-based word replacement, forced alignment or LLM correction. Empty transcription is a valid result with a warning. Confidence is a model signal, not measured accuracy.

## API examples

```bash
curl -F 'file=@test/Vienna.wav' -F 'title=Vienna' http://127.0.0.1:8000/api/songs
curl http://127.0.0.1:8000/api/jobs/JOB_ID
curl http://127.0.0.1:8000/api/songs/SONG_ID/lyrics
curl -H 'Range: bytes=0-1023' http://127.0.0.1:8000/api/songs/SONG_ID/instrumental
```

Use actual returned IDs. See [Jose's integration guide](docs/frontend-integration.md) and [exported OpenAPI](docs/openapi.json).

## Verification

```bash
.venv/bin/python -m pytest -q
node tests/player.test.cjs
.venv/bin/python -m compileall -q app
.venv/bin/python -m pip check
```

Tests use generated synthetic audio, isolated temporary SQLite/storage and an explicit fake pipeline; no network, weights, private songs or GPU required. In this managed execution environment, TestClient's thread/event-loop transport hangs inside the restricted sandbox; the suite runs normally with approved host execution. This is not an application dependency change.

See [acceptance results](docs/acceptance.md) for exact GPU/test/browser evidence and limits. Listening quality and alignment accuracy require owner review. For a manual demo: upload a rights-cleared WAV, watch stages, and open the ready song. Choose a phrase from the list; the workspace edits one phrase at a time. Click a word in its readable lyric text (Shift-click for a contiguous range). Delete erroneous words, use **Split before selection** before a phrase's first word, or move edge selections to the neighboring phrase. **Phrase options → Merge with next** joins adjacent phrases; the **More** menu moves edge selections. These operations preserve retained word timestamps; split gaps stay instrumental. **Add words** uses an available gap or explicitly chosen times without shifting existing words. Phrase boundaries cannot exclude their words.

Use **Play phrase** or **Play selected words** for a bounded preview; it stops automatically at the interval's end. Isolated vocals are the default, with instrumental available. Both sources drive karaoke highlighting from their own `audio.currentTime`, and starting one pauses the other. Timing handles share a fixed phrase scale; zoom scrolls that scale, while exact fields and keyboard arrows provide 0.01-second adjustments. Undo/redo affects the local draft, including after saving; **Save lyrics** explicitly persists changes. Reload discards a draft only after confirmation. A revision conflict retains local edits. Real-song listening and alignment accuracy remain owner acceptance.

## Troubleshooting and deployment limits

Health 503 with worker offline: start the paired launcher; avoid duplicate workers. GPU unavailable: check `setup.sh --check` in the actual host environment; do not change drivers or force-unload another model. PIPELINE_FAILED: inspect the private attempt log and verify caches/dependencies, then retry in the console. JOB_TIMEOUT: inspect track length and local GPU availability. Artifacts are unavailable until ready. A stale lyric save returns 409; reload explicitly, keeping local edits until you choose to discard them.

This MVP has no authentication, user authorization, rate limiting, TLS, multi-user isolation or automatic retention policy. Add these, proxy/body limits, abuse controls, backup/restore policy and copyright terms before public hosting. There is no user-facing job cancellation or pitch/tempo control. Shared GPU scheduling requires an optional external provider. Do not expose this local developer service publicly.

Git was initialized in place after adding ignore rules. The sandbox exposed an empty read-only `.git` mount, so initialization required host execution. No second repository, commit or remote push was created.
# OpenMic
