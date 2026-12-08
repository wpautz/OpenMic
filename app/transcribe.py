"""Standalone wrapper for the shared general-purpose audio algorithm."""
import json
from pathlib import Path
import sys


def main():
    # The reusable runtime has no dependency on a municipal or resource service.
    from angel_audio_runtime import transcribe
    model,out=Path(sys.argv[1]),Path(sys.argv[2])
    result=transcribe(out/'vocals.wav',model,profile='music')
    (out/'lyrics.raw.json').write_text(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()
