#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ $# -ne 1 || ! -f "$1" ]]; then
  echo "Usage: bash openmic-test.sh /path/to/song.wav" >&2; exit 2
fi
SONG="$(realpath "$1")"
cd "$ROOT"
command -v ffmpeg >/dev/null || { echo 'ffmpeg is required (sudo apt install ffmpeg)'; exit 1; }
export TORCH_HOME="$ROOT/models/demucs"
export HF_HOME="$ROOT/models/huggingface"
export OPENMIC_ROOT="$ROOT"
mkdir -p "$TORCH_HOME" "$HF_HOME" "$ROOT/output"
if [[ ! -x .venv/bin/python ]]; then python3 -m venv .venv; fi
source .venv/bin/activate
if [[ ! -f .venv/.openmic-installed ]]; then
  python -m pip install --upgrade pip
  python -m pip install torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cu124
  python -m pip install 'numpy==2.2.6' 'demucs==4.0.1' 'faster-whisper==1.1.1' 'ctranslate2==4.6.0' 'nvidia-cublas-cu12>=12.4,<13' 'nvidia-cudnn-cu12>=9,<10'
  python -m pip check
  touch .venv/.openmic-installed
fi
LIBS="$(python - <<'PY'
import pathlib, sysconfig
p = pathlib.Path(sysconfig.get_paths()['purelib']) / 'nvidia'
print(':'.join(str(x) for x in p.glob('*/lib') if x.is_dir()))
PY
)"
export LD_LIBRARY_PATH="$LIBS${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
python - <<'PY'
import os
from pathlib import Path
import torch
from demucs.pretrained import get_model
from faster_whisper.utils import download_model
assert torch.cuda.is_available(), 'CUDA unavailable; check driver and PyTorch installation.'
print('GPU:', torch.cuda.get_device_name(0), flush=True)
print('Downloading Demucs...', flush=True)
get_model('htdemucs')
print('Downloading Whisper...', flush=True)
download_model('large-v3', output_dir=str(Path(os.environ['OPENMIC_ROOT']) / 'models/whisper/large-v3'))
PY
RUN="$(mktemp -d "$ROOT/output/run-XXXXXXXX")"
export RUN
# Separate in its own process so CUDA memory is released before transcription.
START=$SECONDS
python -m demucs -n htdemucs --two-stems vocals -d cuda -o "$RUN/stems" -- "$SONG"
export DEMUCS_SECONDS=$((SECONDS-START))
STEMS="$RUN/stems/htdemucs/$(basename "${SONG%.*}")"
mv "$STEMS/vocals.wav" "$RUN/vocals.wav"
mv "$STEMS/no_vocals.wav" "$RUN/instrumental.wav"
python - <<'PY'
import json, os, time
from pathlib import Path
from faster_whisper import WhisperModel
root, run = Path(os.environ['OPENMIC_ROOT']), Path(os.environ['RUN'])
start = time.monotonic()
model = WhisperModel(str(root / 'models/whisper/large-v3'), device='cuda', compute_type='float16', local_files_only=True)
segments, info = model.transcribe(str(run / 'vocals.wav'), beam_size=5, word_timestamps=True, vad_filter=False, condition_on_previous_text=False)
rows = []
for i, s in enumerate(segments, 1):
    rows.append({'id': i, 'start': s.start, 'end': s.end, 'text': s.text.strip(), 'words': [{'start': w.start, 'end': w.end, 'text': w.word, 'probability': w.probability} for w in (s.words or [])]})
    print(f'[{s.start:.2f} - {s.end:.2f}] {s.text.strip()}', flush=True)
(run / 'lyrics.json').write_text(json.dumps({'duration': info.duration, 'language': info.language, 'segments': rows}, ensure_ascii=False, indent=2), encoding='utf-8')
(run / 'metadata.json').write_text(json.dumps({'demucs_model': 'htdemucs', 'whisper_model': 'large-v3', 'device': 'cuda', 'demucs_seconds': int(os.environ['DEMUCS_SECONDS']), 'whisper_seconds': round(time.monotonic()-start, 2), 'segments': len(rows)}, indent=2), encoding='utf-8')
if not rows: print('WARNING: No lyrics detected; inspect vocals.wav.')
PY
printf '\nResults: %s\n' "$RUN"
