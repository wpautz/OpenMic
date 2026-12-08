"""Real model acceptance against an isolated local API and persistent worker."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import httpx
from app.config import ROOT
from app.schemas import Lyrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--audio', required=True, type=Path)
    parser.add_argument('--require-words', action='store_true')
    parser.add_argument('--report', type=Path, default=ROOT/'data/acceptance/latest.json')
    args = parser.parse_args()
    if not args.audio.is_file():
        parser.error('Audio fixture is missing')
    with tempfile.TemporaryDirectory(prefix='openmic-acceptance-') as directory:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        env = dict(os.environ, OPENMIC_DATA_DIR=directory, OPENMIC_DB_PATH=str(Path(directory)/'openmic.sqlite3'),
                   OPENMIC_PORT=str(port), OPENMIC_HOST='127.0.0.1', OPENMIC_PIPELINE='real',
                   OPENMIC_DEPLOYMENT_MODE='standalone', OPENMIC_GPU_PROVIDER='standalone',
                   OPENMIC_AUTH_REQUIRED='false')
        def command(action):
            return subprocess.run([sys.executable, '-m', 'app.lifecycle', action], cwd=ROOT,
                                  env=env, check=True, capture_output=True, text=True, timeout=60)
        began = time.monotonic()
        try:
            print(command('start').stdout, flush=True)
            with httpx.Client(base_url=f'http://127.0.0.1:{port}', timeout=60) as client:
                r = client.get('/api/health'); r.raise_for_status()
                runtime = r.json()['runtime']
                with args.audio.open('rb') as source:
                    r = client.post('/api/songs', files={'file': (args.audio.name, source, 'audio/wav')}, data={'title':'Local processing verification'})
                r.raise_for_status()
                created = r.json(); sid=created['song']['id']; jid=created['job']['id']
                previous = None
                while time.monotonic()-began < float(env.get('OPENMIC_JOB_TIMEOUT_SECONDS','7200'))+60:
                    r=client.get('/api/jobs/'+jid); r.raise_for_status(); job=r.json()
                    stage=job['stage']
                    if stage != previous:
                        print('Stage:',stage,flush=True); previous=stage
                    if job['status']=='failed':
                        logs=list(Path(directory).glob('songs/*/attempt-*/private.log'))
                        detail=logs[0].read_text()[-6000:] if logs else ''
                        raise RuntimeError(f'{job.get("error")}\n{detail}')
                    if job['status']=='completed':
                        break
                    time.sleep(1)
                else:
                    raise TimeoutError('Acceptance deadline exceeded')
                path='/api/songs/'+sid
                doc=client.get(path+'/lyrics').json(); Lyrics.model_validate(doc)
                words=sum(len(s['words']) for s in doc['segments'])
                if args.require_words and not words:
                    raise AssertionError('Expected timed words in the vocal fixture')
                for artifact in ('vocals','instrumental'):
                    r=client.get(path+'/'+artifact, headers={'Range':'bytes=0-127'})
                    assert r.status_code==206 and r.content[:4]==b'RIFF'
                metadata=client.get(path+'/metadata').json()
                for source in Path(directory).glob('songs/*/attempt-*/*.wav'):
                    subprocess.run(['ffmpeg','-v','error','-xerror','-i',str(source),'-f','null','-'],check=True,timeout=60)
                saved=client.put(path+'/lyrics',json=doc); saved.raise_for_status()
                revision=saved.json()['revision']
                assert client.get('/dev/songs/'+sid).status_code==200
                print(command('restart').stdout,flush=True)
                assert client.get(path).json()['status']=='ready'
                assert client.get(path+'/lyrics').json()['revision']==revision
                r=client.get(path+'/lyrics'); r.raise_for_status(); assert r.json()['revision']==revision
                r=client.delete(path); assert r.status_code==204
                assert client.get(path).status_code==404
                report={'passed':True,'fixture':args.audio.name,'runtime':runtime,'words':words,
                        'elapsed_seconds':time.monotonic()-began,'metadata':metadata,
                        'checks':['real_inference','stems_decode','range_playback','lyric_schema','save','song_page','restart_persistence','export','delete']}
                args.report.parent.mkdir(parents=True, exist_ok=True)
                args.report.write_text(json.dumps(report,indent=2)+'\n')
                print(json.dumps(report,indent=2),flush=True)
        finally:
            print(command('stop').stdout,flush=True)


if __name__=='__main__':
    main()
