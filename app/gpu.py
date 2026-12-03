"""GPU access provider API v1. No scheduler or inference dependencies."""
from dataclasses import dataclass
from importlib.metadata import entry_points
import time
from typing import Protocol

API_VERSION = 1
ENTRY_POINT_GROUP = 'openmic.gpu_providers'


class GpuAccessError(RuntimeError):
    """Public errors deliberately exclude provider diagnostics and secrets."""
    messages = {
        'GPU_PROVIDER_UNAVAILABLE': 'GPU access provider unavailable. Check its installation and configuration.',
        'GPU_WAIT_TIMEOUT': 'Timed out waiting for GPU availability. Check the scheduler, then retry this song.',
        'GPU_ACCESS_LOST': 'GPU access could not be verified. Processing stopped; check the scheduler before retrying.',
        'GPU_RELEASE_FAILED': 'GPU cleanup or release could not be verified. Restart the worker only after resolving scheduler ownership.',
    }

    def __init__(self, code):
        self.code = code
        super().__init__(self.messages[code])


@dataclass(frozen=True)
class GpuRequest:
    api_version: int
    request_id: str
    device: str
    workloads: tuple[str, ...]


class GpuLease(Protocol):
    def check(self) -> None: ...
    def release(self) -> None: ...


class PendingAccess(Protocol):
    def poll(self) -> GpuLease | None: ...
    def cancel(self) -> None: ...


class GpuProvider(Protocol):
    def request(self, request: GpuRequest) -> PendingAccess: ...


class StandaloneLease:
    def check(self):
        pass

    def release(self):
        pass


class StandalonePending:
    def poll(self):
        return StandaloneLease()

    def cancel(self):
        pass


class StandaloneProvider:
    def request(self, request):
        return StandalonePending()


def load_provider(name):
    if name == 'standalone':
        return StandaloneProvider()
    try:
        matches = list(entry_points(group=ENTRY_POINT_GROUP, name=name))
        if len(matches) != 1:
            raise ValueError('Expected exactly one provider')
        provider = matches[0].load()()
        if not callable(getattr(provider, 'request', None)):
            raise TypeError('Provider must implement request')
        return provider
    except Exception as exc:
        raise GpuAccessError('GPU_PROVIDER_UNAVAILABLE') from exc


def acquire(provider, request, timeout, heartbeat, cancelled, interval=.25):
    pending = None
    deadline = time.monotonic() + timeout
    try:
        pending = provider.request(request)
        while True:
            if cancelled():
                raise InterruptedError('Worker stopping')
            if time.monotonic() >= deadline:
                raise GpuAccessError('GPU_WAIT_TIMEOUT')
            heartbeat()
            lease = pending.poll()
            if lease is not None:
                # A late grant must be returned, never used to start inference.
                if cancelled() or time.monotonic() >= deadline:
                    try:
                        lease.release()
                    except Exception as cleanup:
                        raise GpuAccessError('GPU_RELEASE_FAILED') from cleanup
                    if cancelled():
                        raise InterruptedError('Worker stopping')
                    raise GpuAccessError('GPU_WAIT_TIMEOUT')
                return lease
            time.sleep(min(interval, max(0, deadline-time.monotonic())))
    except BaseException as exc:
        if pending is not None:
            try:
                pending.cancel()
            except Exception as cleanup:
                raise GpuAccessError('GPU_RELEASE_FAILED') from cleanup
        if isinstance(exc, (GpuAccessError, InterruptedError, KeyboardInterrupt, SystemExit)):
            raise
        raise GpuAccessError('GPU_PROVIDER_UNAVAILABLE') from exc
