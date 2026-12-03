# Optional GPU scheduling

OpenMic works on its own by default. `OPENMIC_GPU_PROVIDER=standalone` keeps ordinary local inference behavior and requires no scheduler, additional package, or setup.

If you share a GPU with other applications, install an adapter for your scheduler in OpenMic's `.venv`, then set its registered provider name:

```bash
# In .env, which scripts/run-dev.sh loads:
OPENMIC_GPU_PROVIDER=my_scheduler
OPENMIC_GPU_WAIT_TIMEOUT_SECONDS=900
```

Restart OpenMic using its normal launcher after changing configuration. Provider selection is explicit; OpenMic never discovers a running scheduler or changes modes automatically. When an external provider is configured, failures never fall back to standalone inference. `OPENMIC_PIPELINE=fake` uses no GPU and bypasses external providers.

Jobs show **Waiting for GPU availability** while waiting and **Returning GPU access** during release. API clients see stages `waiting_for_gpu` and `releasing_gpu`; job status remains `running` and song status remains `processing`. A single grant covers both separation and transcription. Access is returned before CPU-only output validation and publication.

The GPU wait deadline is separate from `OPENMIC_JOB_TIMEOUT_SECONDS`. Queue waiting does not consume the processing deadline. Wait timeout fails the attempt with `GPU_WAIT_TIMEOUT`; retry the song once the scheduler is available. This is separate from the CLI's client-side wait timeout, which does not stop the server job.

## Adapter API v1

The scheduler integration is a separate trusted Python package. OpenMic imports no agent frameworks and implements no model switching, scheduler service, backend registration, or scheduler-specific wire protocol. Its extension module is `app.gpu`, which imports no inference runtime or server.

Register a zero-argument provider factory using standard Python package entry points:

```toml
# In the adapter package's pyproject.toml:
[project.entry-points."openmic.gpu_providers"]
my_scheduler = "my_scheduler_openmic:make_provider"
```

Install the package into the same environment as the worker:

```bash
.venv/bin/python -m pip install /path/to/adapter
```

The factory returns an object implementing these structural protocols from `app.gpu`:

```python
class GpuProvider:
    def request(self, request: GpuRequest) -> PendingAccess: ...

class PendingAccess:
    def poll(self) -> GpuLease | None: ...
    def cancel(self) -> None: ...

class GpuLease:
    def check(self) -> None: ...
    def release(self) -> None: ...
```

`GpuRequest` is a frozen dataclass with:

- `api_version`: currently `1`; reject unsupported versions.
- `request_id`: globally unique attempt identity (`attempt-<job UUID>`), useful for correlation and recovery. A retry receives a different identity.
- `device`: OpenMic's device setting, currently `cuda`. The adapter maps this to a scheduler-specific physical device identity from its own configuration.
- `workloads`: `('separation', 'transcription')`. Memory estimates, device UUIDs, endpoint identities, and capability registration belong in the adapter/scheduler configuration, not hardcoded OpenMic defaults.

Factory construction must not allocate GPU memory, acquire a grant, or start background work. `request()` submits the request and returns promptly. `poll()` is nonblocking (or has a short bounded network timeout): return `None` when pending, or a lease only after ownership is granted. OpenMic calls it approximately every 250 ms and maintains its own worker heartbeat while waiting. The timeout cannot interrupt a blocking third-party call, so adapters must bound their transport calls. OpenMic does not spawn abandoned acquisition threads.

`cancel()` must be safe to repeat and handle grant/cancel races. After it returns, pending work must not acquire access later; any raced grant must be safely returned or durably fenced by the scheduler. OpenMic calls cancel on acquisition failures, shutdown, and timeout, including a late grant it has already returned. Adapter submission must itself clean up/fence uncertainty if `request()` raises before returning a pending object.

The adapter owns scheduler lease renewal, including any necessary background heartbeats. `check()` must return promptly and raise if ownership is lost or uncertain. OpenMic checks before each inference stage and during subprocess polling. On failure it stops its inference process group, skips subsequent stages, and attempts release. `release()` stops renewal only after the scheduler's release/drain protocol finishes. It must not declare memory free merely because a lease expired or an HTTP acknowledgement arrived. Set a bounded release transport timeout appropriate to the scheduler.

OpenMic stops and waits for the inference process group before calling release. CPU-only finalization happens afterward. Scheduler verification must additionally account for its backend and observed memory; OpenMic is not a replacement for that verification. Adapters and scheduler registrations should identify only this application's owned work and must never terminate unrelated processes.

### Recovery and failures

Adapters are trusted executable code with the worker's permissions. Read credentials from private runtime configuration or environment variables; never put secrets into request IDs or checked-in configuration. Detailed exceptions are chained locally; public job errors use fixed messages without provider credentials or raw exception text.

Stable public error codes:

- `GPU_PROVIDER_UNAVAILABLE`: missing/duplicate entry point, factory failure, or acquisition transport/provider failure.
- `GPU_WAIT_TIMEOUT`: access was not granted before the wait deadline.
- `GPU_ACCESS_LOST`: a lease check failed; inference was stopped.
- `GPU_RELEASE_FAILED`: cleanup, pending cancellation, or release could not be verified. The worker marks readiness unavailable and leaves later queued jobs untouched. Resolve scheduler ownership before restarting it.

The scheduler/adapter must retain uncertain allocations across worker or coordinator crashes. A worker restart is not evidence of GPU release. OpenMic preserves its existing child markers and interrupted-job recovery, but does not persist scheduler tokens or reconcile a scheduler on the operator's behalf. The adapter must implement durable ownership/recovery or rely on its scheduler's equivalent fencing; a scheduler that treats client death or lease expiry as proof of GPU cleanup does not satisfy this contract.

In external mode, OpenMic skips parent-process CUDA device probes at startup and during processing to avoid creating an unmanaged CUDA context. Local prerequisite checks still run; the scheduler determines admission and the inference children initialize CUDA only after the grant. `scripts/setup.sh --check` checks adapter installation without acquiring a grant, so it does not prove scheduler reachability or free GPU capacity. Verify those with the scheduler's own diagnostics.

Test adapters with synthetic audio and a fake scheduler before real GPU use. Cover pending admission, cancellation races, lost renewal, failed cleanup/release, crashes, and safe recovery. Core contract tests are in `tests/test_gpu.py`; they use temporary files and mocked inference without CUDA or external schedulers.


## Angel-Brain adapter

The companion `project-angel-openmic` package registers provider `angel_brain`.
Install it and the updated `project-angel-brain` package into this worker's environment.
Set `OPENMIC_GPU_PROVIDER=angel_brain`, `OPENMIC_ANGEL_BRAIN_CONFIG` to its configuration
JSON, and provide the capability token through the configured private environment
variable. Configure its managed OpenMic backend in the existing Brain authority;
do not create a second scheduler. See the companion package's README and examples.

### Optional trusted child-execution extension

API v1 leases may additionally implement `run_stage(operation, out, deadline,
heartbeat)` and `stop()`. `operation` is `separation` or `transcription`; `out` is the
existing attempt directory; `deadline` uses this worker's monotonic clock; the
callback maintains worker heartbeat, shutdown and ownership checks. A configured
adapter with this extension supervises inference remotely rather than launching
OpenMic's local child. Its method must finish only after stage success or raise;
there is no local fallback after remote execution failure. It owns process tracking,
crash recovery and deadline enforcement, including when the worker disappears.

The pipeline calls optional `stop()` during cleanup before `release()`, and always
attempts release even if stop reports uncertainty. The scheduler must fence delayed
start RPCs against released/expired leases. Generic API v1 providers without these
methods retain the existing local subprocess behavior. Factory construction and
fake mode behavior remain unchanged. Heavy frameworks stay in OpenMic's environment.

For Angel-Brain, one grant covers both stages. Brain launches only the configured
Demucs and transcription commands under its own supervision. Durable process
receipts, cancellation fencing, external GPU observations and the existing arena's
release/restoration protocol prevent reassignment on an acknowledgement alone.
Standalone remains an explicit independently operated mode, never a failure fallback.
