import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import signal
import shutil
import subprocess
import sys
import sysconfig
import time
from app.config import ROOT
from app.processes import identity, stop_group, group_active
from app.services.lyric_timing import generated_lyrics
from app.gpu import API_VERSION, GpuRequest, GpuAccessError, acquire, load_provider

CHECKPOINT = '955717e8-8726e21a.th'

def environment(config):
    env = os.environ.copy()
    env.update(TORCH_HOME=str(config.models/'demucs'), HF_HOME=str(config.models/'huggingface'), HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    libs = Path(sysconfig.get_paths()['purelib']) / 'nvidia'
    env.setdefault('OMP_NUM_THREADS', '8')
    env.setdefault('VECLIB_MAXIMUM_THREADS', '8')
    env['LD_LIBRARY_PATH'] = ':'.join(str(x) for x in libs.glob('*/lib')) + ':' + env.get('LD_LIBRARY_PATH', '')
    return env

def preflight(config, gpu_access=True):
    if config.pipeline == 'fake':
        return {'ready': True, 'mode': 'FAKE — no AI inference', 'gpu': None, 'checks': {}}
    checks = {'ffmpeg': bool(shutil.which('ffmpeg')), 'ffprobe': bool(shutil.which('ffprobe'))}
    from app.local_models import verify
    integrity = verify(config.models)
    checks['demucs_checkpoint'] = all(value for name, value in integrity.items() if name.startswith('demucs/'))
    checks['whisper_files'] = all(value for name, value in integrity.items() if name.startswith('whisper/'))
    gpu = None
    if not gpu_access:
        # External ownership must precede even inference-library initialization.
        # Package discovery is a local prerequisite check, not GPU readiness.
        checks['inference_packages'] = all(importlib.util.find_spec(name) is not None
            for name in ('torch', 'torchaudio', 'soundfile', 'faster_whisper', 'ctranslate2'))
        return {'ready': all(checks.values()), 'mode': 'real', 'gpu': None,
                'checks': checks, 'readiness_scope': 'local_prerequisites'}
    try:
        import torch
        import torchaudio
        import soundfile
        import faster_whisper
        import ctranslate2
        separation = config.separation_device
        transcription = config.transcription_device
        if separation == 'cuda' or transcription == 'cuda':
            checks['cuda'] = torch.cuda.is_available()
            if checks['cuda']:
                gpu = torch.cuda.get_device_name(0)
        if separation == 'mps':
            checks['mps'] = torch.backends.mps.is_available()
            if checks['mps']:
                gpu = 'Apple Metal'
        checks['transcription_compute_type'] = config.transcription_compute_type in ctranslate2.get_supported_compute_types(transcription)
        checks['audio_backend'] = 'soundfile' in torchaudio.list_audio_backends()
    except Exception:
        checks['imports'] = False
    return {'ready': all(checks.values()), 'mode': 'real', 'gpu': gpu, 'checks': checks,
            'hardware': hardware_name(), 'separation_device': config.separation_device,
            'transcription_device': config.transcription_device,
            'compute_type': config.transcription_compute_type}

def hardware_name():
    import platform
    if platform.system() == 'Darwin':
        try:
            return subprocess.check_output(['sysctl', '-n', 'machdep.cpu.brand_string'],
                                           text=True, stderr=subprocess.DEVNULL, timeout=2).strip()
        except (OSError, subprocess.SubprocessError):
            return 'Apple Silicon' if platform.machine() == 'arm64' else 'Mac'
    return platform.machine()


class Pipeline:
    def __init__(self, config, provider=None, cancelled=lambda: False):
        self.config = config
        self.child = None
        self.child_record = None
        self.peak_child_rss = 0
        self.provider = provider
        self.cancelled = cancelled
        self.gpu_blocked = False

    def group_active(self):
        if self.child is None:
            return False
        return group_active(self.child.pid)

    def stop(self):
        if self.child is None:
            return
        if self.child_record:
            stop_group(self.child_record, owned=True)
        self.child.wait(timeout=5)

    def run_child(self, args, out, deadline, heartbeat):
        with (out/'private.log').open('ab') as log:
            self.child_record = None
            self.child = subprocess.Popen(args, cwd=ROOT, env=environment(self.config), stdout=log, stderr=log, start_new_session=True)
            try:
                # PID/group is durable for recovery before another job may start.
                self.child_record = identity(self.child.pid)
                if self.child_record is None and self.child.poll() is None:
                    raise RuntimeError('Cannot verify inference child identity')
                if self.child_record:
                    marker = out/'child.json.tmp'
                    with marker.open('w') as handle:
                        json.dump(self.child_record, handle)
                        handle.flush()
                        os.fsync(handle.fileno())
                    marker.replace(out/'child.json')
                while self.child.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError('Pipeline deadline exceeded')
                    import psutil
                    try:
                        proc = psutil.Process(self.child.pid)
                        self.peak_child_rss = max(self.peak_child_rss, sum(p.memory_info().rss for p in [proc, *proc.children(recursive=True)] if p.is_running()))
                    except psutil.Error:
                        pass
                    heartbeat()
                    time.sleep(.25)
                if self.child.returncode:
                    raise RuntimeError('Inference child failed; inspect private attempt log')
            finally:
                self.stop()
                (out/'child.json').unlink(missing_ok=True)
                self.child = None

    def run_inference(self, lease, operation, args, out, deadline, heartbeat):
        # Optional trusted adapter extension. The scheduler owns process launch and
        # verified cleanup; generic API v1 providers retain the local child path.
        execute = getattr(lease, 'run_stage', None)
        if callable(execute):
            return execute(operation, out, deadline, heartbeat)
        return self.run_child(args, out, deadline, heartbeat)

    def run(self, source, out, duration, stage, heartbeat):
        start = time.monotonic()
        timings = {}
        if self.gpu_blocked:
            raise GpuAccessError('GPU_RELEASE_FAILED')
        if self.cancelled():
            raise InterruptedError('Worker stopping')
        # Fake mode does not use a GPU or load external adapters.
        provider = self.provider
        if provider is None:
            provider = load_provider('standalone' if self.config.pipeline == 'fake' else self.config.gpu_provider)
        external = self.config.pipeline != 'fake' and self.config.gpu_provider != 'standalone'
        if external:
            stage('waiting_for_gpu')
        wait_start = time.monotonic()
        try:
            lease = acquire(provider, GpuRequest(API_VERSION, out.name, self.config.device,
                            ('separation', 'transcription')), self.config.gpu_wait_timeout,
                            heartbeat, self.cancelled)
        except GpuAccessError as exc:
            if exc.code == 'GPU_RELEASE_FAILED':
                self.gpu_blocked = True
            raise
        if external:
            timings['gpu_wait_seconds'] = time.monotonic() - wait_start

        def guarded_heartbeat():
            if self.cancelled():
                raise InterruptedError('Worker stopping')
            try:
                lease.check()
            except Exception as exc:
                raise GpuAccessError('GPU_ACCESS_LOST') from exc
            heartbeat()

        try:
            guarded_heartbeat()
            deadline = time.monotonic() + self.config.timeout
            if not preflight(self.config, gpu_access=not external)['ready']:
                raise RuntimeError('Local inference prerequisites unavailable; run setup --check')
            stage('separating')
            t = time.monotonic()
            if self.config.pipeline == 'fake':
                for name in ('vocals.wav','instrumental.wav'):
                    shutil.copyfile(source, out/name)
            else:
                guarded_heartbeat()
                self.run_inference(lease, 'separation', [sys.executable,'-m','demucs','-n','htdemucs','--two-stems','vocals','-d',self.config.separation_device,'-o',str(out/'stems'),'--',str(source)], out, deadline, guarded_heartbeat)
                stems = out/'stems/htdemucs'/source.stem
                shutil.move(stems/'vocals.wav', out/'vocals.wav')
                shutil.move(stems/'no_vocals.wav', out/'instrumental.wav')
            timings['separation_seconds'] = time.monotonic()-t
            stage('transcribing')
            t = time.monotonic()
            if self.config.pipeline == 'fake':
                raw = {'duration': duration, 'language': 'en', 'segments': []}
                (out/'lyrics.raw.json').write_text(json.dumps(raw))
            else:
                guarded_heartbeat()
                self.run_inference(lease, 'transcription', [sys.executable,'-m','app.transcribe',str(self.config.models/'whisper/large-v3'),str(out), '--device', self.config.transcription_device, '--compute-type', self.config.transcription_compute_type],out,deadline,guarded_heartbeat)
                raw = json.loads((out/'lyrics.raw.json').read_text())
            timings['transcription_seconds'] = time.monotonic()-t
        finally:
            # Do not release ownership until our inference child has exited.
            try:
                self.stop()
                # Status updates must not prevent the ownership return.
                try:
                    if external:
                        stage('releasing_gpu')
                finally:
                    try:
                        stop_owned = getattr(lease, 'stop', None)
                        if callable(stop_owned):
                            stop_owned()
                    finally:
                        lease.release()
            except BaseException as exc:
                self.gpu_blocked = True
                raise GpuAccessError('GPU_RELEASE_FAILED') from exc
        stage('finalizing')
        from app.services.storage import Storage
        storage = Storage(self.config)
        for name in ('vocals.wav','instrumental.wav'):
            if abs(storage.validate(out/name)-duration) > .25:
                raise ValueError('Stem duration mismatch')
        lyrics, warnings = generated_lyrics(raw, duration)
        if not lyrics.segments:
            warnings.append('No lyrics detected; instrumental-only result')
        (out/'lyrics.json').write_text(lyrics.model_dump_json())
        timings['total_seconds'] = time.monotonic()-start
        metadata = dict(timings, peak_child_rss_bytes=self.peak_child_rss, demucs_model='htdemucs' if self.config.pipeline == 'real' else 'fake',whisper_model='large-v3' if self.config.pipeline == 'real' else 'fake',device=self.config.device if self.config.pipeline == 'real' else 'none',separation_device=self.config.separation_device,transcription_device=self.config.transcription_device,transcription_compute_type=self.config.transcription_compute_type,mode=self.config.pipeline,language=lyrics.language,source_duration=duration,transcription_duration=raw['duration'],duration_difference=raw['duration']-duration,segments=len(lyrics.segments),words=sum(len(s.words) for s in lyrics.segments),warnings=warnings,packages={p:importlib.metadata.version(p) for p in ('torch','torchaudio','demucs','faster-whisper','ctranslate2','av','soundfile')})
        (out/'metadata.json').write_text(json.dumps(metadata))
        return lyrics.model_dump_json(), timings
