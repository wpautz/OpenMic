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


def identity(pid):
    try:
        fields = Path(f'/proc/{int(pid)}/stat').read_text().rsplit(')', 1)[1].split()
        if fields[0] == 'Z':
            return None
        return {'pid': int(pid), 'start': fields[19]}
    except (OSError, ValueError, IndexError):
        return None


def alive(record):
    return bool(record and identity(record['pid']) == record)


def belongs(pid, role, config):
    try:
        proc = Path(f'/proc/{pid}')
        if (proc/'cwd').resolve() != ROOT:
            return False
        args = (proc/'cmdline').read_bytes().split(b'\0')
        args = [a.decode() for a in args if a]
        signatures = {'worker': ['-m','app.worker'], 'supervisor': ['-m','app.lifecycle','supervise'], 'api': ['-m','uvicorn','app.main:app']}
        signature = signatures[role]
        if args[1:1+len(signature)] != signature or Path(args[0]).name not in ('python','python3','python3.13'):
            return False
        env = dict(item.split(b'=',1) for item in (proc/'environ').read_bytes().split(b'\0') if b'=' in item)
        data = Path(env.get(b'OPENMIC_DATA_DIR', b'data').decode())
        if not data.is_absolute():
            data = ROOT/data
        return data.resolve() == config.data
    except (OSError, ValueError, IndexError, KeyError):
        return False


def managed(config):
    records = []
    # Discovery also adopts the original shell launcher, which had no PID file.
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        pid = int(proc.name)
        for role in ('supervisor','worker','api'):
            if belongs(pid, role, config):
                record = identity(pid)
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
        # Durable markers contain PID and Linux start time, preventing PID reuse.
        if alive(child):
            proc = Path(f'/proc/{child["pid"]}')
            args = (proc/'cmdline').read_bytes().split(b'\0')
            if (proc/'cwd').resolve()!=ROOT or args[1:3] not in ([b'-m',b'demucs'],[b'-m',b'app.transcribe']):
                raise RuntimeError('Unrecognized inference child; restart aborted')
            for sig, seconds in ((signal.SIGTERM,5),(signal.SIGKILL,5)):
                if alive(child):
                    os.killpg(child['pid'],sig)
                    deadline=time.monotonic()+seconds
                    while alive(child) and time.monotonic()<deadline:
                        time.sleep(.1)
            if alive(child):
                raise RuntimeError('Inference child has not exited; restart aborted')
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
