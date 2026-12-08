import json
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
import pytest
from app.config import Config, ROOT
from app.processes import identity, stop_group
from app.services.pipeline import Pipeline
from app.transcribe import transcribe


def test_stage_configuration(monkeypatch, tmp_path):
    for name in ('OPENMIC_DEVICE', 'OPENMIC_SEPARATION_DEVICE', 'OPENMIC_TRANSCRIPTION_DEVICE', 'OPENMIC_TRANSCRIPTION_COMPUTE_TYPE'):
        monkeypatch.delenv(name, raising=False)
    config = Config(data=tmp_path, device='mps')
    assert config.separation_device == 'mps'
    assert config.transcription_device == 'cpu'
    assert config.transcription_compute_type == 'int8'
    with pytest.raises(ValueError, match='Unsupported'):
        Config(data=tmp_path, transcription_device='mps')


def test_transcription_device_and_music_contract(monkeypatch, tmp_path):
    calls = {}
    word = SimpleNamespace(start=.2, end=.7, word=' Hello', probability=.8)
    segment = SimpleNamespace(start=.2, end=.7, text=' Hello ', words=[word])
    class Model:
        def __init__(self, path, **kwargs):
            calls['model'] = kwargs
        def transcribe(self, path, **kwargs):
            calls['options'] = kwargs
            return iter([segment]), SimpleNamespace(duration=1, language='en')
    monkeypatch.setitem(sys.modules, 'faster_whisper', SimpleNamespace(WhisperModel=Model))
    result = transcribe(tmp_path/'vocals.wav', tmp_path/'model', 'cpu', 'int8')
    assert calls['model']['device'] == 'cpu'
    assert calls['model']['compute_type'] == 'int8'
    assert calls['model']['local_files_only'] is True
    assert calls['options'] == dict(beam_size=5, word_timestamps=True, vad_filter=False, condition_on_previous_text=False)
    assert result['segments'][0]['words'][0] == dict(start=.2, end=.7, text=' Hello', probability=.8)
    assert result['device'] == 'cpu' and result['duration'] == 1


def test_recovery_does_not_signal_reused_identity(tmp_path):
    proc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'], cwd=ROOT, start_new_session=True)
    try:
        record = identity(proc.pid)
        with pytest.raises(RuntimeError, match='identity changed'):
            stop_group(dict(record, start='different'), owned=True)
        assert proc.poll() is None
    finally:
        proc.terminate(); proc.wait(timeout=5)


def test_recovery_refuses_unrecognized_command(tmp_path):
    proc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'], cwd=ROOT, start_new_session=True)
    try:
        with pytest.raises(RuntimeError, match='Unrecognized'):
            stop_group(identity(proc.pid))
        assert proc.poll() is None
    finally:
        proc.terminate(); proc.wait(timeout=5)


def test_model_manifest_detects_corruption(tmp_path, monkeypatch):
    import app.local_models as models
    import hashlib
    target=tmp_path/'model.bin'; target.write_bytes(b'valid')
    monkeypatch.setattr(models, 'MANIFEST', {'sha256': {'model.bin': hashlib.sha256(b'valid').hexdigest()}})
    assert all(models.verify(tmp_path).values())
    target.write_bytes(b'corrupt')
    assert not all(models.verify(tmp_path).values())


def test_raw_engine_metadata_is_not_lyric_content():
    from app.services.lyric_timing import generated_lyrics
    raw = dict(duration=1, language='en', segments=[], engine='faster-whisper',
               profile='music', device='cpu', compute_type='int8')
    lyrics, warnings = generated_lyrics(raw, 1)
    assert lyrics.duration == 1 and lyrics.segments == []
    assert raw['engine'] == 'faster-whisper'
