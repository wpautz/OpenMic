# OpenMic on Apple Silicon

Status: implemented and installed on the local M4 Pro. See [Mac setup and acceptance](macos.md) for tested commands, results, and remaining validation limits. The specifications below record the original implementation plan; the acceptance document describes the delivered behavior.

## Intended result

Run the API, persistent worker, Demucs separation, Whisper transcription with word timestamps, private library, lyric editor, playback, exports, and restart recovery locally on the MacBook M4 Pro. Local processing must work without Project Angel services or credentials. Retain the existing CUDA and Project Angel modes.

Use ordinary capability descriptions in the UI. Hardware text must come from runtime evidence. Report the host chip separately from the device each inference stage uses; an Apple Silicon host does not prove GPU execution.

## Findings in this checkout

| Area | Evidence | Required work |
| --- | --- | --- |
| Device configuration | `app/config.py` defaults to CUDA and rejects every other device | Validate stage-specific CPU, CUDA and MPS selections; resolve once and publish actual selections |
| Separation | `app/services/pipeline.py` hardcodes Demucs `-d cuda` | Pass resolved separation device; validate htdemucs on selected backend |
| Transcription | `app/transcribe.py` calls bundled `angel_audio_runtime.transcribe`; that wheel hardcodes CUDA/float16 | Add an application-owned local transcription adapter with explicit device/compute type; retain existing CUDA adapter behavior |
| Process management | `app/lifecycle.py`, `app/worker.py`, and `app/services/pipeline.py` read Linux `/proc` for identity, discovery and cleanup | Share portable process identity, discovery, group tracking and recovery code |
| Dependencies | `requirements-app.txt` constrains against a CUDA freeze containing NVIDIA packages, Linux Triton and `+cu124` Torch wheels | Add a separately resolved macOS ARM64 environment; preserve the Linux freeze |
| Setup | `scripts/setup.sh` assumes an existing `.venv`; no platform bootstrap | Provide a Mac installer with isolated environment, model provisioning and diagnostics |
| Readiness | `preflight()` requires CUDA and legacy torchaudio backend enumeration | Check each configured stage's actual execution prerequisites and version-specific audio loading |
| Header | `app/templates/base.html` displays `health.runtime.gpu or health.runtime.mode` | Project Angel mode is a mode fallback, not remote hardware detection; provide structured host/stage information |
| Timing metadata | Pipeline records a single device and fixed package list | Record each engine, model, device and compute type; only inspect relevant packages |
| Timeout | Default entire inference deadline is 600 seconds | Benchmark Mac processing before setting a Mac default; keep deadlines bounded and configurable |
| Optional integration tests | `tests/test_angel_delegation.py` imports external `angel_openmic.municipal` | Keep a separate integration test profile with explicit adapter prerequisites; core Mac installation must not require it |

Host checks observed native `arm64`, macOS 27.0.1, Python 3.12.8, and Homebrew ffmpeg/ffprobe on PATH. No repository `.venv` is present. Hardware/memory sysctl access was restricted, so chip and memory capacity still need a reliable local probe. Existing global Python packages are not a reproducible OpenMic environment.

The global Python's Torch 2.12.0 reports MPS built but MPS unavailable in this execution context. This does not establish whether native execution outside the restricted context can access Metal. The installer must probe its own environment and report the observed result; GPU acceleration remains unverified here.

## Runtime decisions

1. Retain htdemucs and large-v3 as the initial models so platform support does not silently change model quality. Process stages sequentially in separate children to release memory between them.
2. Implement an explicit, fully local CPU route for both stages. For transcription, faster-whisper/CTranslate2 on ARM64 CPU with a supported compute type preserves the existing model format, music settings and timestamp schema. Select compute type by probing supported types; record it rather than assuming float16.
3. Validate Demucs on PyTorch MPS with the exact pinned environment. If unsupported operations require CPU execution, expose that choice and record it. Do not enable a global fallback environment flag and call the entire stage GPU accelerated.
4. Investigate current CTranslate2 MPS only as a separately validated option. The repository's pinned 4.6.0 documentation lists ARM64 CPU and NVIDIA GPU support; current upstream advertises experimental MPS. A generic `device=mps` substitution is not a verified upgrade path. CPU transcription is the initial compatibility route; benchmark it before claiming acceptable full-song speed. An accelerated alternative must preserve word timestamps and pass the same quality checks.
5. Keep `OPENMIC_DEPLOYMENT_MODE=standalone` and `OPENMIC_GPU_PROVIDER=standalone` for local operation. Preserve optional delegation imports and provider ownership boundaries. Avoid CUDA imports/probes for a CPU-only or delegated configuration.
6. Keep `OPENMIC_DEVICE` as a backwards-compatible shorthand; add separation/transcription device and transcription compute-type settings. Explicit unsupported selections fail with actionable diagnostics. Any automatic choice is resolved before job submission and included in readiness and output metadata.

References: [Apple PyTorch installation and MPS](https://developer.apple.com/metal/pytorch/), [CTranslate2 4.6.0 hardware support](https://github.com/OpenNMT/CTranslate2/blob/v4.6.0/docs/hardware_support.md), [current CTranslate2 hardware support](https://github.com/OpenNMT/CTranslate2/blob/master/docs/hardware_support.md), [faster-whisper 1.1.1 implementation](https://github.com/SYSTRAN/faster-whisper/blob/v1.1.1/faster_whisper/transcribe.py). Pin release-specific behavior during implementation; upstream main is not an installation lock.

## Installation script specification

Planned entry point: `scripts/install-macos.sh`.

Planned interface:

```bash
bash scripts/install-macos.sh --check
bash scripts/install-macos.sh --install
bash scripts/install-macos.sh --download-models
bash scripts/install-macos.sh --verify
```

These commands are specifications until the script is implemented.

`--check` is read-only: report OS, native architecture, chip/memory when available, Python, ffmpeg/ffprobe, disk space, environment identity, dependency health and model availability. Reject Rosetta Python. Distinguish installation prerequisites from inference readiness; missing dependencies produce a nonzero result without downloading anything.

`--install` must:

1. Require native Python 3.12 initially, plus ffmpeg/ffprobe. Print exact prerequisite commands when absent. Do not silently install Homebrew, change global Python, or replace system packages.
2. Resolve a tested Torch/torchaudio/Demucs combination in an isolated candidate environment. Start evaluation with matching Torch/torchaudio 2.6.0 ARM64 wheels, Demucs 4.0.1 and the existing faster-whisper/CTranslate2 pair. These are candidates, not a proven Mac lock. Check Demucs transitive requirements and audio I/O before finalizing versions.
3. Separate common web dependencies from platform inference constraints. Produce a complete Mac lock with hashes after resolution and real inference validation. Run `pip check`; ensure no NVIDIA, CUDA or Linux-only package is required. Do not copy the Linux freeze and remove only its NVIDIA lines.
4. Create the final `.venv` at its final path after candidate validation; do not relocate a populated virtual environment, whose console scripts contain absolute paths. Refuse to overwrite an unrelated or incompatible existing environment. Make reruns idempotent for a matching managed environment.
5. Create local settings only if absent. Preserve existing `.env`, secrets and storage paths; report conflicting settings with a proposed local profile. All supported launch/setup/CLI commands must use the same documented environment and trusted configuration loading behavior.
6. Install the app and print the next model/check/run commands. Do not start background services or download weights implicitly.

`--download-models` explicitly provisions Demucs and large-v3 to the configured model directory. Pin the model repository revision, verify all artifacts against a recorded manifest, and use temporary downloads plus atomic publication. Detect interrupted downloads. Existing code verifies only a Demucs filename hash prefix; capture a full trusted digest for the Mac manifest. Routine processing must remain offline.

`--verify` runs package checks, platform-aware preflight and a small real inference probe using locally cached weights and a documented fixture. Missing fixtures/models are explicit failures. Store version/device/timing evidence in a diagnostic report without private audio or tokens. Longer song acceptance is a separate command, not an implicit installer side effect.

Rollback removes only installer-owned candidate environments and incomplete downloads. Preserve songs, SQLite, edits, existing models and prior configuration. Never terminate unrelated processes.

## Implementation script / execution sequence

Use this sequence as the implementation handoff. Source edits belong in a reviewed patch, not a shell script that rewrites Python by text substitution. Planned runtime acceptance entry point: `scripts/verify-macos.sh`.

1. **Dependency proof:** resolve the candidate ARM64 environment in a temporary directory; run imports, `pip check`, audio decode/encode, checkpoint loading, a real Demucs CPU/MPS segment, and faster-whisper CPU transcription with words. Record package versions and limitations. Do not finalize device defaults until these probes pass.
2. **Portable process safety:** add a common process module used by lifecycle, pipeline and worker recovery. Evaluate a pinned `psutil` dependency for native creation time, command, cwd and group membership; do not parse formatted `ps` output for security-sensitive identity. Record PID, creation identity, role, repository and data directory in durable state. Recheck identity and ownership immediately before signals, verify the process is the group leader, and wait for descendants before another worker starts. Reject ambiguous/reused identities without signaling. Handle access-denied processes conservatively. Retain Linux compatibility and existing lock serialization.
3. **Configuration and inference:** implement stage-specific resolution and argument passing. Add a local adapter returning the existing raw transcript contract (`duration`, `language`, segments and timed words/probabilities). Preserve beam size 5, word timestamps, disabled VAD and disabled conditioning on previous text. Avoid modifying the bundled wheel in place. Keep CUDA and delegation behavior covered by regression tests.
4. **Readiness and artifacts:** implement per-stage preflight, offline cache checks, small execution probes where appropriate, and truthful engine/device metadata. Audit macOS directory fsync, atomic replacement, SQLite/WAL, child markers and signal handling with actual execution. Preserve generation publication and original machine transcript semantics.
5. **Installer and launcher:** implement the installer above, the validated lock, consistent configuration loading, and a platform-aware setup entry point. Ensure `./openmic`, foreground launch and start/status/restart/stop use the same environment and data directory.
6. **UI:** display detected chip when available, actual separation/transcription devices, and backend-specific readiness errors. Replace the blanket “GPU unavailable” message when the missing prerequisite is a model, CPU engine or media tool. Use a neutral unknown-hardware value when detection fails. Preserve the explicit fake-mode label.
7. **Acceptance runner:** implement `scripts/verify-macos.sh --audio /absolute/path/to/rights-cleared.wav`. Use an isolated test data directory and free loopback port, preserve normal data, exercise API upload through actual worker completion, and check stems, words, exports and restart persistence. Record results and clean up only verified test-owned processes. Do not use fake inference as evidence of model functionality.
8. **Documentation:** add tested installation/start commands to README, document local configuration and troubleshooting, and publish exact acceptance evidence, including any CPU processing and measured speed/memory limits.

## Completion gates

- Clean native installation from the checked-in Mac lock; second install does not damage state; `pip check` passes.
- Missing ffmpeg, weights, device support or disk capacity causes a clear failure. Normal inference performs no model downloads.
- CPU and any enabled Metal stage complete real inference, with actual devices recorded. No fake output qualifies.
- A representative rights-cleared song completes within the configured deadline. Record duration, wall time per stage, peak memory and model/engine versions. Include a short vocal clip, an instrumental-only case, and a longer track representative of intended use. Establish the supported duration/memory envelope before claiming all configured uploads work.
- Both stems decode and have correct duration; lyric words are finite, ordered and in bounds; browser playback and karaoke highlighting work. Human listening verifies separation and phrase/word alignment quality.
- Edit, save, reload, download, retry, delete and restart preserve expected library state. Exercise standalone access and authenticated ownership flows; real Google sign-in requires its configured local origin/client ID.
- Start twice, stop, restart, Ctrl-C, timeout, forced worker interruption and orphan recovery leave no inference descendants. A reused PID or unrelated port listener is never signaled.
- Run relevant Python tests and all existing Node suites (`player`, `editor`, `auth`), with explicit reporting of optional adapter prerequisites. Add focused regression tests for device routing, native process identity, descendants, cleanup, metadata and offline behavior. Run Linux regression coverage for existing lifecycle semantics before declaring cross-platform support complete.

The remaining uncertainties are the exact resolvable Mac dependency lock, htdemucs MPS operator coverage, real full-song speed/memory, and listening/alignment quality on this machine. They are execution gates, not assumed successes.
