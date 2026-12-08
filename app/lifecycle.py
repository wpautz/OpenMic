"""Local process supervision. Signals only verified OpenMic process identities."""
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from contextlib import contextmanager
from app.config import Config, ROOT
from app.startup import check


from app.processes import identity, alive, stop_group, command_matches
import psutil


def belongs(pid, role, config):
    modules = {'worker': 'app.worker', 'supervisor': 'app.lifecycle', 'api': 'uvicorn'}
    if not command_matches(pid, {modules[role]}):
        return False
    try:
        proc = psutil.Process(pid)
        args = proc.cmdline()
        if role == 'supervisor' and args[3:4] != ['supervise']:
            return False
        if role == 'api' and args[3:4] != ['app.main:app']:
            return False
        data = Path(proc.environ().get('OPENMIC_DATA_DIR', 'data'))
        return (data if data.is_absolute() else ROOT / data).resolve() == config.data
    except (psutil.Error, OSError):
        return False


def managed(config):
    records = []
    for proc in psutil.process_iter():
        for role in ('supervisor', 'worker', 'api'):
            if belongs(proc.pid, role, config):
                record = identity(proc.pid)
                if record:
                    records.append(dict(record, role=role))
                break
    return records


def live(record):
    return alive({k:record[k] for k in ('pid','start')})


@contextmanager
def control(config):
    config.data.mkdir(parents=True,exist_ok=True)
    with (config.data/'control.lock').open('a+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def save_state(config, children):
    temp = config.data/'runtime.json.tmp'
    temp.write_text(json.dumps({'supervisor':identity(os.getpid()),'children':children}))
    temp.replace(config.data/'runtime.json')


def terminate(records, config, grace=20):
    for r in records:
        if live(r) and belongs(r['pid'],r['role'],config):
            try:
                os.kill(r['pid'],signal.SIGTERM)
            except ProcessLookupError:
                pass
    deadline = time.monotonic()+grace
    while any(live(r) for r in records) and time.monotonic()<deadline:
        time.sleep(.1)
    for r in records:
        if live(r) and belongs(r['pid'],r['role'],config):
            try:
                os.kill(r['pid'],signal.SIGKILL)
            except ProcessLookupError:
                pass
    deadline = time.monotonic()+5
    while any(live(r) for r in records) and time.monotonic()<deadline:
        time.sleep(.1)
    if any(live(r) for r in records):
        raise RuntimeError('An OpenMic process has not exited; restart was aborted')


def stop_inference(config):
    for marker in (config.data/'songs').glob('*/attempt-*/child.json'):
        if marker.is_symlink() or not marker.resolve().is_relative_to(config.data):
            continue
        child = json.loads(marker.read_text())
        stop_group(child)
        marker.unlink(missing_ok=True)


def stop(config):
    records = managed(config)
    if records:
        supervisors = [r for r in records if r['role'] == 'supervisor']
        if supervisors:
            terminate(supervisors,config)
        remaining = [r for r in records if r['role'] != 'supervisor' and live(r)]
        if remaining:
            terminate(remaining,config)
    stop_inference(config)
    (config.data/'runtime.json').unlink(missing_ok=True)
    print('OpenMic stopped. API, worker and inference children are shut down.' if records else 'OpenMic is already stopped.',flush=True)


def health(config):
    host = '127.0.0.1' if config.host == '0.0.0.0' else config.host
    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f'http://{host}:{config.port}/api/health',timeout=1) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code==503:
            return json.load(exc)
        return None
    except (OSError,ValueError):
        return None


def start(config):
    if managed(config):
        print(f'OpenMic is already running. Use "bash scripts/run-dev.sh restart" to restart it, or "bash scripts/run-dev.sh stop" to shut it down.',flush=True)
        return
    code,message=check(config)
    if code:
        raise RuntimeError(message)
    env=os.environ.copy()
    env['OPENMIC_DATA_DIR']=str(config.data)
    env['OPENMIC_DB_PATH']=str(config.db)
    with (config.data/'openmic.log').open('ab') as log:
        proc=subprocess.Popen([sys.executable,'-m','app.lifecycle','supervise'],cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=log,stderr=log,start_new_session=True)
    deadline=time.monotonic()+30
    while time.monotonic()<deadline:
        if proc.poll() is not None:
            raise RuntimeError('OpenMic could not start; inspect openmic.log in the configured data directory')
        result=health(config)
        if result and result.get('worker_online'):
            print(f'OpenMic started: http://{config.host}:{config.port}/dev · runtime {result["status"]}',flush=True)
            return
        time.sleep(.2)
    stop(config)
    raise RuntimeError('Startup timed out; inspect openmic.log in the configured data directory')


def supervise(config):
    with (config.data/'supervisor.lock').open('a+') as lock:
        try:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Another OpenMic supervisor is already running')
        stopping=threading.Event()
        signal.signal(signal.SIGTERM,lambda *_:stopping.set())
        signal.signal(signal.SIGINT,lambda *_:stopping.set())
        children=[]
        try:
            for role,args in [('worker',['-m','app.worker']),('api',['-m','uvicorn','app.main:app','--host',config.host,'--port',str(config.port),'--timeout-graceful-shutdown','10'])]:
                proc=subprocess.Popen([sys.executable,*args],cwd=ROOT,start_new_session=True)
                children.append((role,proc))
                save_state(config,[dict(identity(p.pid),role=r) for r,p in children if identity(p.pid)])
            while not stopping.wait(.2):
                if any(p.poll() is not None for _,p in children):
                    break
        finally:
            records=[dict(identity(p.pid),role=r) for r,p in children if identity(p.pid)]
            terminate(records,config,grace=15)
            for _,p in children:
                p.wait()
            stop_inference(config)
            (config.data/'runtime.json').unlink(missing_ok=True)


def main():
    command=sys.argv[1] if len(sys.argv)>1 else 'run'
    if command not in ('start','stop','restart','status','run','supervise'):
        raise SystemExit('Usage: bash scripts/run-dev.sh [start|stop|restart|status|run]')
    config=Config()
    try:
        if command=='supervise':
            supervise(config)
            return
        with control(config):
            if command=='stop':
                stop(config)
            elif command=='restart':
                stop(config)
                start(config)
            elif command=='status':
                processes=managed(config)
                result=health(config) if processes else None
                print('OpenMic stopped.' if not processes else f'OpenMic running · API {(result or {}).get("status","unavailable")} · http://{config.host}:{config.port}/dev')
            else:
                existing=bool(managed(config))
                start(config)
        if command=='run' and not existing:
            print('Ctrl-C shuts down OpenMic. From another terminal: bash scripts/run-dev.sh stop',flush=True)
            try:
                while managed(config):
                    time.sleep(.5)
            except KeyboardInterrupt:
                with control(config):
                    stop(config)
    except KeyboardInterrupt:
        with control(config):
            stop(config)
    except (RuntimeError,OSError,ValueError) as exc:
        print(f'OpenMic: {exc}',file=sys.stderr)
        raise SystemExit(1) from None


if __name__=='__main__':
    main()
