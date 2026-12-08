import json
import os
import sys
from app.config import Config
from app.services.pipeline import environment, preflight

def main():
    config = Config()
    if config.deployment_mode=='project_angel':
        if '--download' in sys.argv:
            raise ValueError('Project Angel mode does not download or initialize inference models')
        print(json.dumps({'ready':True,'mode':'project_angel','gpu':None,'readiness_scope':'delegation_configuration'}))
        return
    os.environ.update(environment(config))
    if '--download' in sys.argv:
        os.environ.pop('HF_HUB_OFFLINE',None)
        os.environ.pop('TRANSFORMERS_OFFLINE',None)
        from app.local_models import download
        download(config)
    if '--verify-models' in sys.argv:
        from app.local_models import verify
        checks = verify(config.models)
        print(json.dumps({'model_integrity': checks}, indent=2))
        if not all(checks.values()):
            raise SystemExit(1)
    result = preflight(config, gpu_access=config.gpu_provider == 'standalone')
    if config.pipeline != 'fake' and config.gpu_provider != 'standalone':
        from app.gpu import load_provider, GpuAccessError
        try:
            load_provider(config.gpu_provider)
            result['checks']['gpu_provider'] = True
        except GpuAccessError as exc:
            result['checks']['gpu_provider'] = False
            result['error'] = str(exc)
        result['ready'] = all(result['checks'].values())
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result['ready'] else 1)

if __name__ == '__main__':
    main()
