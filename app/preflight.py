import json
import os
import sys
from app.config import Config
from app.services.pipeline import environment, preflight

def main():
    config = Config()
    os.environ.update(environment(config))
    if '--download' in sys.argv:
        os.environ.pop('HF_HUB_OFFLINE',None)
        os.environ.pop('TRANSFORMERS_OFFLINE',None)
        from demucs.pretrained import get_model
        from faster_whisper.utils import download_model
        get_model('htdemucs')
        download_model('large-v3',output_dir=str(config.models/'whisper/large-v3'))
    result = preflight(config)
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result['ready'] else 1)

if __name__ == '__main__':
    main()
