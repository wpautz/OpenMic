import hashlib
import importlib.metadata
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
from app.schemas import Lyrics

CHECKPOINT = '955717e8-8726e21a.th'

def environment(config):
    env = os.environ.copy()
    env.update(TORCH_HOME=str(config.models/'demucs'), HF_HOME=str(config.models/'huggingface'), HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    libs = Path(sysconfig.get_paths()['purelib']) / 'nvidia'
    env['LD_LIBRARY_PATH'] = ':'.join(str(x) for x in libs.glob('*/lib')) + ':' + env.get('LD_LIBRARY_PATH', '')
    return env

def preflight(config):
    if config.pipeline == 'fake':
        return {'ready': True, 'mode': 'FAKE — no AI inference', 'gpu': None, 'checks': {}}
    checks = {'ffmpeg': bool(shutil.which('ffmpeg')), 'ffprobe': bool(shutil.which('ffprobe'))}
    checkpoint = config.models/'demucs/hub/checkpoints'/CHECKPOINT
    checks['demucs_checkpoint'] = checkpoint.is_file() and hashlib.sha256(checkpoint.read_bytes()).hexdigest().startswith('8726e21a')
    checks['whisper_files'] = all((config.models/'whisper/large-v3'/f).is_file() for f in ('model.bin','config.json','tokenizer.json','vocabulary.json','preprocessor_config.json'))
    gpu = None
    try:
        import torch
        import torchaudio
        import soundfile
        import faster_whisper
        import ctranslate2
        checks['cuda'] = torch.cuda.is_available()
        checks['audio_backend'] = 'soundfile' in torchaudio.list_audio_backends()
        if checks['cuda']:
            gpu = torch.cuda.get_device_name(0)
    except Exception:
        checks['imports'] = False
    return {'ready': all(checks.values()), 'mode': 'real', 'gpu': gpu, 'checks': checks}

class Pipeline:
    def __init__(self, config):
        self.config = config
        self.child = None

    def stop(self):
        if self.child and self.child.poll() is None:
            os.killpg(self.child.pid, signal.SIGTERM)
            try:
                self.child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(self.child.pid, signal.SIGKILL)
                self.child.wait()

    def run_child(self, args, out, deadline, heartbeat):
        with (out/'private.log').open('ab') as log:
            self.child = subprocess.Popen(args, cwd=ROOT, env=environment(self.config), stdout=log, stderr=log, start_new_session=True)
            # PID/group is durable for recovery before another job may start.
            (out/'child.json').write_text(json.dumps({'pid': self.child.pid, 'start': Path(f'/proc/{self.child.pid}/stat').read_text().split()[21]}))
            try:
                while self.child.poll() is None:
                    if time.monotonic() > deadline:
                        raise TimeoutError('Pipeline deadline exceeded')
                    heartbeat()
                    time.sleep(.25)
                if self.child.returncode:
                    raise RuntimeError('Inference child failed; inspect private attempt log')
            finally:
                self.stop()
                (out/'child.json').unlink(missing_ok=True)
                self.child = None

    def run(self, source, out, duration, stage, heartbeat):
        start = time.monotonic()
        deadline = start + self.config.timeout
        timings = {}
        if not preflight(self.config)['ready']:
            raise RuntimeError('Local inference prerequisites unavailable; run setup --check')
        stage('separating')
        t = time.monotonic()
        if self.config.pipeline == 'fake':
            for name in ('vocals.wav','instrumental.wav'):
                shutil.copyfile(source, out/name)
        else:
            self.run_child([sys.executable,'-m','demucs','-n','htdemucs','--two-stems','vocals','-d','cuda','-o',str(out/'stems'),'--',str(source)], out, deadline, heartbeat)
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
            self.run_child([sys.executable,'-m','app.transcribe',str(self.config.models/'whisper/large-v3'),str(out)],out,deadline,heartbeat)
            raw = json.loads((out/'lyrics.raw.json').read_text())
        timings['transcription_seconds'] = time.monotonic()-t
        stage('finalizing')
        from app.services.storage import Storage
        storage = Storage(self.config)
        for name in ('vocals.wav','instrumental.wav'):
            if abs(storage.validate(out/name)-duration) > .25:
                raise ValueError('Stem duration mismatch')
        warnings = []
        # Only tolerate <=50ms rounding overrun, retain exact raw output.
        for seg in raw['segments']:
            if duration < seg['end'] <= duration+.05:
                seg['end'] = duration
                warnings.append('Clamped <=50ms end rounding to audio duration')
            for w in seg['words']:
                if seg['end'] < w['end'] <= seg['end']+.05:
                    w['end'] = seg['end']
                    warnings.append('Clamped <=50ms word end rounding to segment')
        lyrics = Lyrics.model_validate({**raw,'duration':duration,'revision':1})
        if not lyrics.segments:
            warnings.append('No lyrics detected; instrumental-only result')
        (out/'lyrics.json').write_text(lyrics.model_dump_json())
        timings['total_seconds'] = time.monotonic()-start
        metadata = dict(timings, demucs_model='htdemucs' if self.config.pipeline == 'real' else 'fake',whisper_model='large-v3' if self.config.pipeline == 'real' else 'fake',device=self.config.device if self.config.pipeline == 'real' else 'none',mode=self.config.pipeline,language=lyrics.language,source_duration=duration,transcription_duration=raw['duration'],duration_difference=raw['duration']-duration,segments=len(lyrics.segments),words=sum(len(s.words) for s in lyrics.segments),warnings=warnings,packages={p:importlib.metadata.version(p) for p in ('torch','torchaudio','demucs','faster-whisper','ctranslate2','av','soundfile')})
        (out/'metadata.json').write_text(json.dumps(metadata))
        return lyrics.model_dump_json(), timings
