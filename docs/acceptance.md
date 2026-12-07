# Acceptance evidence — December 1, 2026

## Automated tests

Final `python -m pytest -q`: **26 passed, 1 warning in 2.91s**, using Python 3.13.5 and the existing virtual environment. The warning is Starlette's deprecated AnyIO BlockingPortal type alias, not a failing test. No GPU/network/model/private song dependency in automated tests. Host execution was needed in this managed session because restricted-sandbox TestClient startup hung in the event-loop portal; no package downgrade was used.

Tests cover distinct upload IDs, byte limits, invalid WAV/UUID/missing song, unsafe filename handling, active deletion rejection, partial artifact gating, WAV byte Range 206/416, managed deletion isolation, symlink protection, orphan upload locks/recovery, interrupted deletion recovery, worker lifetime lock, atomic concurrent claim, failed/interrupted/timeout jobs, process timeout termination/reaping, retry attempts/races, restarted persistence, lyrics schema/order/bounds/empty results, optimistic revision conflicts, escaped malicious text, raw transcript retention, dev disabled/partials/upload/retry/delete, CSRF/Origin, default/explicit CORS, readiness and absence of private storage paths in API output.

`node tests/player.test.cjs`: **6 boundary assertions passed**, including word/segment start and exclusive end, instrumental gap and line-only segment. Both JS files pass `node --check`. `python -m compileall -q app` passes. `python -m pip check`: **No broken requirements found**. Every captured AI lock entry remains present at the same version in the resulting environment. No formatter/linter was configured; no extra lint toolchain was added.

## Real GPU acceptance

Owner explicitly confirmed Aimee was suspended before testing. Sandbox CUDA visibility was false, but the approved host preflight reported **NVIDIA GeForce RTX 3090**, CUDA available, SoundFile backend, ffmpeg/ffprobe and local model caches ready. No unrelated service or GPU workload was managed.

First real REST upload: `test/Vienna.wav`, **214.466667 seconds**. POST returned **202 queued in 0.244s**. Real offline Demucs `htdemucs` and Whisper `large-v3`, CUDA float16, isolated sequential children:

- Separation wall time: **7.310377488s**.
- Transcription wall time: **7.850057565s**.
- Pipeline total wall time: **15.521975112s** (excludes upload/queue and final DB commit).
- Result: **ready/completed**, **34 segments, 281 words**, language en, **no warnings**.
- Transcription/audio duration difference: **0.0000205s**. Validated complete stems and strict lyric timing contract; no timing shifts.
- Instrumental byte request returned **206**.

Retained demo song ID: `b39be1f3-8fff-4de5-b956-97bc6e615a18`. Original machine transcript and prototype output remain intact. Exact-document REST save advanced revision 1→2; browser save advanced 2→3; browser aligned-word capitalization correction advanced 3→4, with changed-word probability null. Original machine recognition confidence remains in the raw transcript. API and worker were stopped and restarted; ready artifacts and revision 4 persisted.


Final-build disposable second Vienna run also completed: **6.862743343s separation, 7.380106583s transcription, 14.596705758s total**. Polling observed every real state: queued → separating → transcribing → finalizing → completed. Maximum combined job-status plus health request latency during this run was **0.010231375s**. The disposable song was deleted through REST (204), then returned 404 and its managed directory was absent; the retained first song and revision 4 remained intact. Live OpenAPI exactly matched the exported JSON.

## Browser smoke checks

Used the in-app browser against the local running app:

- Uploaded generated, noncopyrighted 3-second WAV through the real HTMX form against a visibly labeled fake worker; received queued state and later ready result. Form reset only after success.
- Opened real Vienna through the library and confirmed GPU/readiness and measured processing metadata.
- Native instrumental playback advanced. Native keyboard seeking to approximately **17.157s** while paused showed the interval's active word highlighted; instrumental gap at beginning showed neutral text.
- Browser lyric save succeeded; edited an existing word and verified persisted revision/null confidence over REST.
- Starting isolated vocals paused the instrumental (instrumental paused=true, vocals paused=false).
- Captured browser console had no errors at the inspected point. Screenshot: `docs/console-preview.jpg`.

These are smoke checks, not exhaustive browser compatibility/accessibility/mobile tests. Synthetic interval tests establish deterministic boundary logic, not musical alignment accuracy.

## Remaining limits

Audio listening, subjective stem quality and transcription accuracy against ground truth remain **owner acceptance**. No human listening or accuracy claim is made here. Optional Seal processing was not performed. Responsive CSS is implemented but a full mobile/device/browser matrix and screen-reader audit were not performed. Public deployment/authentication/multi-user authorization, rate limits, TLS, retention policy, forced alignment and Hermes GPU arbitration are outside this milestone.

No React changes, model/driver upgrades, Aimee configuration changes, unrelated service changes or remote Git pushes were made. Local Git was initialized with private storage ignored. The demo server is loopback-only; startup/restart commands and public-hosting prerequisites are in README.

## Lifecycle management follow-up

Added `bash scripts/run-dev.sh start|stop|restart|status` and foreground `run` (the no-argument default). Verified adoption/restart of the previous shell-launched live instance, stop with no remaining OpenMic processes, port release for restart, and background startup with the original Vienna and lyric revision 4 intact. No unrelated services or new GPU inference were used for lifecycle verification.

Final regression suite after lifecycle changes: **35 passed, 1 deprecation warning in 6.70s**. Added real-process tests using temporary storage/fake inference for start/restart/stop, duplicate start, data persistence, idempotent stop, status, foreground Ctrl-C, PID start-time protection, unrelated listener safety, and orphan inference process cleanup. Lifecycle controls serialize concurrent commands and never use a port-based kill or broad process-name kill.


## Phrase editor follow-up — December 6, 2026

Implemented manual word insertion/deletion, contiguous selections, phrase split/merge, neighboring phrase movement, editable boundaries, fixed-scale timing handles with zoom, exact times, draft undo/redo and bounded vocals/instrumental previews. The persisted JSON/API shape is unchanged. Saving matches unchanged word confidence across phrase and index changes.

Verification: **78 Python tests passed** (one existing Starlette deprecation warning), plus the player and editor Node suites. Synthetic fixtures cover the reported three-phrase correction sequence, unchanged timestamps, insertion gaps, invalid edits, revision-safe history, interval playback replacement/errors, and first-use metadata loading. API checks cover structural persistence, stale revisions and confidence preservation.

Browser review used disposable synthetic lyrics and a silent WAV, with no edits to stored songs: deleted a stray leading word, split a phrase across an instrumental gap, checked keyboard navigation and the layout at 390 px width. Both stems automatically paused after a selected interval of 1.00–1.20 seconds; observed media positions were 1.205833 and 1.203393 seconds. The first-load preview issue found during that review was fixed and covered by an editor regression test. Browser console inspection reported no errors at the inspected point. This is a browser smoke check, not an exhaustive accessibility/device audit.

Real-song audition and subjective timing/alignment quality remain owner acceptance. No new GPU inference, active-service restart or stored lyric correction was performed for this change.


### Focused workspace redesign

Replaced repeated per-phrase forms with a compact phrase navigator and one active editing workspace. Readable lyric words are the primary selection surface. Phrase playback is prominent; selected word text and exact two-decimal times are grouped together. A single proportional timing strip has draggable endpoint handles, with keyboard and zoom support. Phrase options, phrase text editing and insertion are expandable controls. On narrow screens the phrase navigator becomes a horizontal strip. Static asset URLs are versioned to prevent the old editor script/styles being reused with the new template.

The player/editor Node suites and **14 lyric API/developer-page tests** passed. Browser smoke checks covered phrase navigation, deletion, splitting with automatic focus of the new phrase, 0.01-second keyboard timing, bounded vocal playback and a 390 px responsive viewport without page overflow. Existing saved lyrics and running backend services were not changed.
