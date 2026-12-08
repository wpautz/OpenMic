# OpenMic on Apple Silicon

OpenMic is installed and running on this MacBook at **http://127.0.0.1:8000/dev**. The local profile uses Apple Metal for htdemucs separation and CPU int8 for faster-whisper large-v3 transcription with word timestamps. No remote inference service or credentials are needed. The models are cached locally, and ordinary inference is offline.

## Install and run

Requires native Apple Silicon, macOS 14 or later, Python 3.12, ffmpeg and ffprobe, and at least 6 GiB free disk space for setup. This installation was validated on macOS 27.0.1, Apple M4 Pro, 24 GiB unified memory. Install missing host prerequisites explicitly (`brew install python@3.12 ffmpeg` when using Homebrew); the installer does not change system software.

```bash
# Set OPENMIC_PYTHON to your native Python 3.12 if python3 selects another version.
bash scripts/install-macos.sh --install
bash scripts/install-macos.sh --download-models
bash scripts/install-macos.sh --check
bash scripts/run-dev.sh start
./openmic health
```

`--install` creates a managed `.venv` and installs `requirements-macos.lock.txt` with SHA256 verification. It preserves an existing `.env` and refuses to overwrite an unmanaged environment. A failed install can be rerun; it is not announced as complete until pip succeeds. Models download only through the explicit download command, use a fixed repository revision, and publish each verified artifact atomically. An interrupted partial model set fails readiness and can be repaired by repeating the download command.

`--check` does not install or download. It verifies package consistency, media tools, all model hashes, device availability and transcription compute type. `scripts/setup.sh` dispatches to the Mac installer on macOS. The launcher, CLI and setup scripts all load the same trusted shell `.env` configuration.

```bash
bash scripts/run-dev.sh status
bash scripts/run-dev.sh restart
bash scripts/run-dev.sh stop
bash scripts/run-dev.sh          # foreground; Ctrl-C stops its instance
```

Start is idempotent. Stop/restart manage verified OpenMic processes and their inference groups; they preserve the database, original audio, finished songs and edited lyrics. Interrupted jobs can be retried. A port occupied by another service is reported without stopping it. The app is bound to loopback. Settings and model/data files are ignored by Git.

## Local profile

The installer creates these inference settings if `.env` does not exist:

```dotenv
OPENMIC_DEPLOYMENT_MODE=standalone
OPENMIC_DEVICE=mps
OPENMIC_SEPARATION_DEVICE=mps
OPENMIC_TRANSCRIPTION_DEVICE=cpu
OPENMIC_TRANSCRIPTION_COMPUTE_TYPE=int8
OPENMIC_JOB_TIMEOUT_SECONDS=7200
OPENMIC_GPU_PROVIDER=standalone
OPENMIC_PIPELINE=real
```

For CPU separation set `OPENMIC_DEVICE=cpu` and `OPENMIC_SEPARATION_DEVICE=cpu`. Stage overrides take precedence over the common device setting. Unsupported explicit selections fail readiness; processing does not silently switch engines or models. Demucs itself performs its spectral operations on CPU when using MPS; its neural network runs on Metal. Whisper runs on CPU in this profile. The header and output metadata identify both stages. No global MPS fallback or checkpoint deserialization exception is enabled.

The existing Linux CUDA dependency freezes are retained. Project Angel mode is also retained; its external municipal adapter remains a separate prerequisite. A Mac installation does not require that adapter. CUDA and Linux runtime behavior still require validation on their respective hardware after cross-platform changes.

## Verification

```bash
.venv/bin/python -m pytest -q
node tests/player.test.cjs
node tests/editor.test.cjs
node tests/auth.test.cjs
.venv/bin/python -m compileall -q app
.venv/bin/python -m pip check
bash scripts/verify-macos.sh --audio /absolute/path/to/rights-cleared.wav --require-words
```

The real-audio runner uses a temporary data directory and an available loopback port, preserving the normal library. It validates real inference, decodable stems, byte-range playback responses, lyric schema, save/export, rendered song page, persistence through restart, and deletion. It stops only its test instance. Its report defaults to `data/acceptance/latest.json`. Omit `--require-words` for instrumental fixtures. Fake-mode unit tests do not count as inference acceptance.

On December 8, 2026, the full 134.51-second [Daisy Bell recording performed by Edward M. Favor in 1894](https://commons.wikimedia.org/wiki/File:Daisy_Bell_sung_by_Edward_M._Favor_denoised.ogg) passed real processing and the API acceptance checks. Wikimedia identifies the recording as public domain in the United States. Denoising is credited to Artoria2e5. The downloaded Ogg SHA1 was `28cf9f8097612997af10ca14c639a83ef7716607`; it was converted to stereo 44.1 kHz WAV for upload. No fixture is automatically downloaded by the installer.

Measured acceptance run: 8.28 seconds separation, 39.70 seconds transcription, 48.31 seconds pipeline total, 52.59 seconds including API/restart checks. Sampled peak inference-child RSS was 3.25 GiB; this is process RSS, not a complete measure of unified GPU memory. Five segments and 21 timed words were published. A second normal-library run completed in 47.12 seconds. The public-domain demo remains ready in the library.

Additional real acceptance runs passed the same API/persistence checks: an original spoken fixture using CPU for both stages produced 39 timed words in 27.02 seconds including checks; an eight-second synthetic instrumental tone completed with Metal separation in 19.98 seconds including checks. Whisper generated four spurious words for that tone, so this verifies the processing route, not correct instrumental detection.

The machine-readable evidence is in [macos-acceptance.json](macos-acceptance.json).

A clean second virtual environment successfully installed the entire hash-locked Mac dependency set. Package consistency and the three Node test suites passed. Native Python lifecycle tests covered duplicate start, restart persistence, Ctrl-C, unrelated listeners, inference timeout, descendants and orphan recovery. Final Python suite: 97 passed, one optional external-adapter test skipped; the skip requires an adapter that is not needed for local processing.

## Validation limits and troubleshooting

The old cylinder recording demonstrates complete processing but is a difficult transcription fixture: only 21 words were recognized. It does not establish lyric completeness or listening quality on modern songs. Listening and word alignment accuracy need review on your intended recordings. Performance is measured for this fixture and this machine; the 900-second upload ceiling is not a benchmark guarantee.

The native browser automation service stalled and failed during verification. HTTP-rendered pages, playback byte ranges, and the JavaScript player/editor/auth test suites were checked; an interactive visual/listening review was not completed. Google sign-in unit tests pass, but a live Google login needs a configured client ID and authorized localhost origin.

If processing is unavailable, run `bash scripts/install-macos.sh --check` in a normal terminal and inspect `data/openmic.log`. Restricted tool contexts can report Metal unavailable even when the native terminal supports it. A missing/corrupt model requires `--download-models`. A full disk requires freeing space before retrying. Restart after changing runtime settings. Do not delete lock files to stop the application.
