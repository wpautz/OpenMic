"""Offline music transcription with explicit execution device and timed words."""
import argparse
import json
import math
from pathlib import Path


def transcribe(source, model_path, device, compute_type):
    from faster_whisper import WhisperModel
    model = WhisperModel(str(model_path), device=device, compute_type=compute_type,
                         local_files_only=True, cpu_threads=8)
    segments, info = model.transcribe(str(source), beam_size=5, word_timestamps=True,
                                      vad_filter=False, condition_on_previous_text=False)
    rows = []
    for index, segment in enumerate(segments, 1):
        words = [dict(start=w.start, end=w.end, text=w.word, probability=w.probability)
                 for w in (segment.words or [])]
        if not all(math.isfinite(float(t)) for t in (segment.start, segment.end)):
            raise ValueError('Nonfinite timestamp')
        rows.append(dict(id=index, start=segment.start, end=segment.end,
                         text=segment.text.strip(), words=words))
        if len(rows) > 50000:
            raise ValueError('Transcript limit')
    return dict(duration=info.duration, language=info.language, segments=rows,
                engine='faster-whisper', profile='music', device=device, compute_type=compute_type)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('model', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--device', choices=['cpu', 'cuda'], default='cuda')
    parser.add_argument('--compute-type', default='float16')
    args = parser.parse_args()
    result = transcribe(args.out/'vocals.wav', args.model, args.device, args.compute_type)
    (args.out/'lyrics.raw.json').write_text(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
