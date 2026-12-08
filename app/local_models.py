"""Explicit, revision-pinned downloads and offline artifact integrity checks."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from app.config import ROOT

MANIFEST = json.loads((ROOT/'docs/local-models.json').read_text())


def valid(path, digest):
    if not path.is_file() or path.is_symlink():
        return False
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest() == digest


def verify(models):
    return {name: valid(models/name, digest) for name, digest in MANIFEST['sha256'].items()}


def download(config):
    from huggingface_hub import snapshot_download
    import urllib.request
    config.models.mkdir(parents=True, exist_ok=True)
    missing = {name: digest for name, digest in MANIFEST['sha256'].items()
               if not valid(config.models/name, digest)}
    if not missing:
        return
    required = 4 * 1024**3
    if shutil.disk_usage(config.models).free < required:
        raise RuntimeError('At least 4 GiB of free disk space is required for model provisioning')
    with tempfile.TemporaryDirectory(prefix='.download-', dir=config.models) as temp:
        staging = Path(temp)
        for name, digest in missing.items():
            if name.startswith('demucs/'):
                target = staging/name
                target.parent.mkdir(parents=True, exist_ok=True)
                urllib.request.urlretrieve('https://dl.fbaipublicfiles.com/demucs/hybrid_transformer/'+target.name, target)
        whisper = [Path(name).name for name in missing if name.startswith('whisper/')]
        if whisper:
            snapshot_download(MANIFEST['whisper_repository'], revision=MANIFEST['whisper_revision'],
                              allow_patterns=whisper, local_dir=staging/'whisper/large-v3')
        for name, digest in missing.items():
            if not valid(staging/name, digest):
                raise RuntimeError(f'Model integrity verification failed: {name}')
        for name in missing:
            target = config.models/name
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(staging/name, target)
