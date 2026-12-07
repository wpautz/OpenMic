"""Scheduler compatibility checks; no CUDA, network, or live application state."""
import json
import sys
import time
from types import SimpleNamespace

import pytest

from app import gpu
from app.services.pipeline import Pipeline


class Lease:
    def __init__(self, events):
        self.events = events
        self.lost = False
        self.release_failed = False

    def check(self):
        self.events.append('check')
        if self.lost:
            raise RuntimeError('private token')

    def release(self):
        self.events.append('release')
        if self.release_failed:
            raise RuntimeError('private token')


class Provider:
    def __init__(self, events, polls=0):
        self.events, self.polls = events, polls
        self.lease = Lease(events)

    def request(self, request):
        self.request_info = request
        self.events.append('request')
        return self

    def poll(self):
        self.events.append('poll')
        if self.polls:
            self.polls -= 1
            return None
        return self.lease

    def cancel(self):
        self.events.append('cancel')


def request():
    return gpu.GpuRequest(1, 'attempt-example', 'cuda', ('separation', 'transcription'))


def test_entry_point_loading(monkeypatch):
    provider = Provider([])
    monkeypatch.setattr(gpu, 'entry_points', lambda **kw: [SimpleNamespace(load=lambda: lambda: provider)] if kw == {'group': 'openmic.gpu_providers', 'name': 'example'} else [])
    assert gpu.load_provider('example') is provider
    assert isinstance(gpu.load_provider('standalone'), gpu.StandaloneProvider)
    with pytest.raises(gpu.GpuAccessError, match='provider unavailable'):
        gpu.load_provider('missing')
    monkeypatch.setattr(gpu, 'entry_points', lambda **kw: [None, None])
    with pytest.raises(gpu.GpuAccessError):
        gpu.load_provider('example')


def test_wait_cancel_timeout_and_late_grant(monkeypatch):
    events = []
    provider = Provider(events, polls=2)
    lease = gpu.acquire(provider, request(), 1, lambda: events.append('heartbeat'), lambda: False, interval=.001)
    assert lease is provider.lease
    assert events.count('heartbeat') == 3
    with pytest.raises(InterruptedError):
        gpu.acquire(provider, request(), 1, lambda: None, lambda: True)
    assert events[-1] == 'cancel'
    with pytest.raises(gpu.GpuAccessError) as error:
        gpu.acquire(Provider(events, polls=1000), request(), .002, lambda: None, lambda: False, interval=.001)
    assert error.value.code == 'GPU_WAIT_TIMEOUT'
    clock = iter([0, 0, 2])
    monkeypatch.setattr(gpu.time, 'monotonic', lambda: next(clock))
    with pytest.raises(gpu.GpuAccessError) as error:
        gpu.acquire(provider, request(), 1, lambda: None, lambda: False)
    assert error.value.code == 'GPU_WAIT_TIMEOUT'
    assert events[-2:] == ['release', 'cancel']


def setup_pipeline(config, tmp_path, monkeypatch):
    config.pipeline = 'real'
    config.gpu_provider = 'example'
    events = []
    provider = Provider(events)
    pipeline = Pipeline(config, provider=provider)
    source = tmp_path/'source.wav'
    source.write_bytes(b'audio')
    out = tmp_path/'attempt-test'
    out.mkdir()
    monkeypatch.setattr('app.services.pipeline.preflight', lambda config, gpu_access: {'ready': True})
    monkeypatch.setattr('app.services.storage.Storage.validate', lambda *a: 1)
    monkeypatch.setattr('app.services.pipeline.importlib.metadata.version', lambda p: 'test')

    def child(args, folder, deadline, heartbeat):
        heartbeat()
        assert deadline > time.monotonic()
        if 'demucs' in args:
            events.append('separation')
            stems = folder/'stems/htdemucs/source'
            stems.mkdir(parents=True)
            (stems/'vocals.wav').write_bytes(b'vocals')
            (stems/'no_vocals.wav').write_bytes(b'instrumental')
        else:
            events.append('transcription')
            (folder/'lyrics.raw.json').write_text(json.dumps({'duration': 1, 'language': 'en', 'segments': []}))

    monkeypatch.setattr(pipeline, 'run_child', child)
    return pipeline, provider, source, out, events


def test_one_grant_and_release_before_finalization(config, tmp_path, monkeypatch):
    pipeline, provider, source, out, events = setup_pipeline(config, tmp_path, monkeypatch)
    document, timings = pipeline.run(source, out, 1, events.append, lambda: None)
    assert json.loads(document)['duration'] == 1
    assert events.count('request') == events.count('release') == 1
    assert events.index('waiting_for_gpu') < events.index('separation') < events.index('transcription') < events.index('release') < events.index('finalizing')
    assert provider.request_info.request_id == out.name
    assert 'gpu_wait_seconds' in timings


def test_lost_access_stops_before_next_stage(config, tmp_path, monkeypatch):
    pipeline, provider, source, out, events = setup_pipeline(config, tmp_path, monkeypatch)
    original = pipeline.run_child
    def child(*args):
        original(*args)
        provider.lease.lost = True
    monkeypatch.setattr(pipeline, 'run_child', child)
    with pytest.raises(gpu.GpuAccessError) as error:
        pipeline.run(source, out, 1, events.append, lambda: None)
    assert error.value.code == 'GPU_ACCESS_LOST'
    assert 'transcription' not in events
    assert events[-1] == 'release'


def test_release_failure_fences_following_work(config, tmp_path, monkeypatch):
    pipeline, provider, source, out, events = setup_pipeline(config, tmp_path, monkeypatch)
    provider.lease.release_failed = True
    for _ in range(2):
        with pytest.raises(gpu.GpuAccessError) as error:
            pipeline.run(source, out, 1, events.append, lambda: None)
        assert error.value.code == 'GPU_RELEASE_FAILED'
        assert 'private token' not in str(error.value)
    assert events.count('request') == 1
    assert 'finalizing' not in events


def test_cleanup_failure_retains_ownership(config, tmp_path, monkeypatch):
    pipeline, provider, source, out, events = setup_pipeline(config, tmp_path, monkeypatch)
    monkeypatch.setattr(pipeline, 'stop', lambda: (_ for _ in ()).throw(RuntimeError('still running')))
    with pytest.raises(gpu.GpuAccessError):
        pipeline.run(source, out, 1, events.append, lambda: None)
    assert 'release' not in events and pipeline.gpu_blocked


def test_missing_provider_never_starts_inference(config, tmp_path, monkeypatch):
    pipeline, _, source, out, events = setup_pipeline(config, tmp_path, monkeypatch)
    pipeline.provider = None
    config.gpu_provider = 'not-installed'
    with pytest.raises(gpu.GpuAccessError) as error:
        pipeline.run(source, out, 1, events.append, lambda: None)
    assert error.value.code == 'GPU_PROVIDER_UNAVAILABLE'
    assert 'separation' not in events


def test_inference_failure_releases_after_cleanup(config, tmp_path, monkeypatch):
    pipeline, _, source, out, events = setup_pipeline(config, tmp_path, monkeypatch)
    monkeypatch.setattr(pipeline, 'run_child', lambda *a: (_ for _ in ()).throw(RuntimeError('child failed')))
    monkeypatch.setattr(pipeline, 'stop', lambda: events.append('stop'))
    with pytest.raises(RuntimeError, match='child failed'):
        pipeline.run(source, out, 1, events.append, lambda: None)
    assert events.index('stop') < events.index('release')


def test_wait_does_not_consume_processing_deadline(config, tmp_path, monkeypatch):
    pipeline, provider, source, out, events = setup_pipeline(config, tmp_path, monkeypatch)
    config.timeout = .1
    original = provider.poll
    def slow_poll():
        time.sleep(.15)
        return original()
    monkeypatch.setattr(provider, 'poll', slow_poll)
    pipeline.run(source, out, 1, events.append, lambda: None)


def test_fake_mode_ignores_external_provider(config, monkeypatch, tmp_path):
    config.gpu_provider = 'not-installed'
    pipeline = Pipeline(config)
    source = tmp_path/'source.wav'
    source.write_bytes(b'audio')
    out = tmp_path/'out'
    out.mkdir()
    monkeypatch.setattr('app.services.storage.Storage.validate', lambda *a: 1)
    monkeypatch.setattr('app.services.pipeline.importlib.metadata.version', lambda p: 'test')
    stages = []
    pipeline.run(source, out, 1, stages.append, lambda: None)
    assert 'waiting_for_gpu' not in stages


def test_child_timeout_and_group_cleanup(config, tmp_path):
    pipeline = Pipeline(config)
    with pytest.raises(TimeoutError):
        pipeline.run_child([sys.executable, '-c', 'import time; time.sleep(30)'], tmp_path, time.monotonic()+.05, lambda: None)
    assert pipeline.child is None
    assert not (tmp_path/'child.json').exists()


def test_invalid_wait_timeout(config):
    from app.config import Config
    for value in (0, -1, float('inf'), float('nan')):
        with pytest.raises(ValueError):
            Config(data=config.data, gpu_wait_timeout=value)


def test_worker_exposes_release_failure_and_keeps_next_job_queued(worker, wav):
    import asyncio
    import io
    from starlette.datastructures import UploadFile
    first = asyncio.run(worker.songs.upload(UploadFile(io.BytesIO(wav), filename='first.wav'), None))
    second = asyncio.run(worker.songs.upload(UploadFile(io.BytesIO(wav), filename='second.wav'), None))
    def fail(*args):
        worker.pipeline.gpu_blocked = True
        raise gpu.GpuAccessError('GPU_RELEASE_FAILED')
    worker.pipeline.run = fail
    assert worker.once()
    job = worker.songs.job(first['job']['id'])
    assert job['status'] == 'failed'
    assert job['error']['code'] == 'GPU_RELEASE_FAILED'
    assert worker.readiness['ready'] is False
    assert not worker.once()
    assert worker.songs.job(second['job']['id'])['status'] == 'queued'


def test_shutdown_while_waiting_cancels_pending_access(config, tmp_path, monkeypatch):
    pipeline, provider, source, out, events = setup_pipeline(config, tmp_path, monkeypatch)
    provider.polls = 10
    pipeline.cancelled = lambda: 'poll' in events
    with pytest.raises(InterruptedError):
        pipeline.run(source, out, 1, events.append, lambda: None)
    assert events[-1] == 'cancel'
    assert 'separation' not in events


def test_child_check_failure_reaps_before_return(config, tmp_path):
    pipeline = Pipeline(config)
    def lost():
        raise gpu.GpuAccessError('GPU_ACCESS_LOST')
    with pytest.raises(gpu.GpuAccessError):
        pipeline.run_child([sys.executable, '-c', 'import time; time.sleep(30)'], tmp_path, time.monotonic()+5, lost)
    assert pipeline.child is None
    assert not (tmp_path/'child.json').exists()


def test_descendant_is_stopped_after_leader_exits(config, tmp_path):
    pipeline = Pipeline(config)
    pid_file = tmp_path/'descendant.pid'
    program = (
        'import subprocess,sys; from pathlib import Path; '
        "p=subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); "
        'Path(sys.argv[1]).write_text(str(p.pid))'
    )
    pipeline.run_child([sys.executable, '-c', program, str(pid_file)], tmp_path, time.monotonic()+5, lambda: None)
    from pathlib import Path
    proc = Path('/proc')/pid_file.read_text()/'stat'
    assert not proc.exists() or proc.read_text().rsplit(')', 1)[1].split()[0] in ('Z', 'X')


def test_pipeline_publishes_word_envelope_and_preserves_raw(config, tmp_path, monkeypatch):
    pipeline, provider, source, out, events = setup_pipeline(config, tmp_path, monkeypatch)
    raw = {'duration': 1, 'language': 'en', 'segments': [
        {'id': 1, 'start': .2, 'end': .8, 'text': 'Hello world', 'words': [
            {'start': .06, 'end': .4, 'text': 'Hello', 'probability': .9},
            {'start': .5, 'end': .9, 'text': ' world', 'probability': .8}]}]}
    original = pipeline.run_child
    def child(args, folder, deadline, heartbeat):
        original(args, folder, deadline, heartbeat)
        if 'demucs' not in args:
            (folder/'lyrics.raw.json').write_text(json.dumps(raw))
    monkeypatch.setattr(pipeline, 'run_child', child)
    document, _ = pipeline.run(source, out, 1, events.append, lambda: None)
    line = json.loads(document)['segments'][0]
    assert (line['start'], line['end']) == (.06, .9)
    assert line['words'] == raw['segments'][0]['words']
    assert json.loads((out/'lyrics.raw.json').read_text()) == raw
    assert json.loads((out/'lyrics.json').read_text()) == json.loads(document)
    assert 'Expanded line 1' in json.loads((out/'metadata.json').read_text())['warnings'][0]
