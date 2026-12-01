"""Isolated, offline Whisper inference; invoked only by the worker."""
import json
from pathlib import Path
import sys
from faster_whisper import WhisperModel

def main():
    model_path, out = Path(sys.argv[1]), Path(sys.argv[2])
    model = WhisperModel(str(model_path), device='cuda', compute_type='float16', local_files_only=True)
    segments, info = model.transcribe(str(out/'vocals.wav'), beam_size=5, word_timestamps=True, vad_filter=False, condition_on_previous_text=False)
    rows = [{'id':i,'start':s.start,'end':s.end,'text':s.text.strip(),'words':[{'start':w.start,'end':w.end,'text':w.word,'probability':w.probability} for w in (s.words or [])]} for i,s in enumerate(segments,1)]
    (out/'lyrics.raw.json').write_text(json.dumps({'duration':info.duration,'language':info.language,'segments':rows},ensure_ascii=False))

if __name__ == '__main__':
    main()
