import os
import socket
import subprocess
import sys
import time
import json
import httpx
from app.config import ROOT
from app.lifecycle import alive, identity, managed, stop_inference


def test_lifecycle_restart_and_stop(config,wav):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        config.port=sock.getsockname()[1]
    env=os.environ.copy()
    env.update(OPENMIC_DATA_DIR=str(config.data),OPENMIC_PIPELINE='fake',OPENMIC_PORT=str(config.port),OPENMIC_HOST='127.0.0.1')
    env.pop('OPENMIC_DB_PATH',None)
    def command(name):
        r=subprocess.run([sys.executable,'-m','app.lifecycle',name],cwd=ROOT,env=env,capture_output=True,text=True,timeout=45)
        assert r.returncode==0,r.stdout+r.stderr
        return r.stdout
    base=f'http://127.0.0.1:{config.port}'
    try:
        assert 'started' in command('start')
        first=managed(config)
        assert {r['role'] for r in first}=={'supervisor','api','worker'}
        assert 'already running' in command('start')
        assert {r['pid'] for r in managed(config)}=={r['pid'] for r in first}
        with httpx.Client() as client:
            r=client.post(base+'/api/songs',files={'file':('test.wav',wav)})
            assert r.status_code==202
            sid=r.json()['song']['id']
            until=time.monotonic()+5
            while time.monotonic()<until:
                if client.get(base+'/api/songs/'+sid).json()['status']=='ready':break
                time.sleep(.1)
            assert client.get(base+'/api/songs/'+sid).json()['status']=='ready'
        assert 'started' in command('restart')
        assert all(not alive({k:r[k] for k in ('pid','start')}) for r in first)
        assert {r['pid'] for r in first}.isdisjoint({r['pid'] for r in managed(config)})
        assert httpx.get(base+'/api/songs/'+sid).json()['status']=='ready'
        assert 'running' in command('status')
        assert 'shut down' in command('stop')
        assert not managed(config)
        assert 'already stopped' in command('stop')
        assert 'stopped' in command('status')
    finally:
        subprocess.run([sys.executable,'-m','app.lifecycle','stop'],cwd=ROOT,env=env,capture_output=True,timeout=45)


def test_pid_reuse_is_not_alive():
    record=identity(os.getpid())
    assert alive(record)
    assert not alive(dict(record,start='wrong-start-time'))


def test_unrelated_listener_is_not_stopped(config):
    env=os.environ.copy()
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));sock.listen()
        env.update(OPENMIC_DATA_DIR=str(config.data),OPENMIC_PIPELINE='fake',OPENMIC_PORT=str(sock.getsockname()[1]))
        r=subprocess.run([sys.executable,'-m','app.lifecycle','restart'],cwd=ROOT,env=env,capture_output=True,text=True,timeout=10)
        assert r.returncode==1
        assert 'already in use' in r.stderr
        assert sock.fileno()>=0


def test_orphan_inference_stopped(config):
    # Terminate during module imports, before any model construction; no GPU inference.
    out=config.data/'songs'/'test'/'attempt-test'
    out.mkdir(parents=True)
    proc=subprocess.Popen([sys.executable,'-m','app.transcribe'],cwd=ROOT,start_new_session=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        record=identity(proc.pid)
        (out/'child.json').write_text(json.dumps(record))
        stop_inference(config)
        proc.wait(timeout=5)
        assert not alive(record)
        assert not (out/'child.json').exists()
    finally:
        if proc.poll() is None:
            proc.kill();proc.wait()


def test_foreground_ctrl_c_shutdown(config):
    import signal
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));config.port=sock.getsockname()[1]
    env=os.environ.copy()
    env.update(OPENMIC_DATA_DIR=str(config.data),OPENMIC_PIPELINE='fake',OPENMIC_PORT=str(config.port))
    env.pop('OPENMIC_DB_PATH',None)
    proc=subprocess.Popen([sys.executable,'-m','app.lifecycle','run'],cwd=ROOT,env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
    try:
        until=time.monotonic()+10
        while time.monotonic()<until:
            if {r['role'] for r in managed(config)}=={'supervisor','api','worker'}:break
            time.sleep(.1)
        assert managed(config)
        proc.send_signal(signal.SIGINT)
        stdout,stderr=proc.communicate(timeout=30)
        assert proc.returncode==0,stderr
        assert 'shut down' in stdout
        assert not managed(config)
    finally:
        subprocess.run([sys.executable,'-m','app.lifecycle','stop'],cwd=ROOT,env=env,capture_output=True,timeout=45)
        if proc.poll() is None:
            proc.kill();proc.wait()
