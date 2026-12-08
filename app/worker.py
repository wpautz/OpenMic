import fcntl
import json
import os
from pathlib import Path
import signal
import threading
import time
from uuid import uuid4
from app.config import Config
from app.gpu import GpuAccessError
from app.db import DB, now
from app.services.songs import Songs
from app.services.pipeline import Pipeline, preflight
from app.services.failures import explain_failure, attempt_diagnostic

class WorkerAlreadyRunning(RuntimeError):
    pass


class Worker:
    def __init__(self, config, pipeline=None):
        self.config, self.db = config, DB(config)
        self.songs = Songs(config, self.db)
        self.token = str(uuid4())
        self.stopping = threading.Event()
        self.pipeline = pipeline or Pipeline(config, cancelled=self.stopping.is_set)
        self.lock = None
        self.readiness = None

    def acquire(self):
        self.lock = (self.config.data/'worker.lock').open('a+')
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.lock.close()
            self.lock = None
            raise WorkerAlreadyRunning('OpenMic worker is already running for this data directory; use the existing instance') from None
        # Recovery is performed only under the exclusive lifetime worker lock.
        for marker in self.songs.storage.root.glob('*/attempt-*/child.json'):
            if marker.is_symlink():
                raise RuntimeError('Unsafe child recovery marker')
            child = json.loads(marker.read_text())
            proc = Path(f'/proc/{int(child["pid"])}/stat')
            if proc.exists() and proc.read_text().split()[21] == child['start']:
                os.killpg(child['pid'], signal.SIGTERM)
                until = time.monotonic()+5
                while proc.exists() and time.monotonic() < until:
                    time.sleep(.1)
                if proc.exists():
                    os.killpg(child['pid'], signal.SIGKILL)
            marker.unlink()
        with self.db.connect(True) as c:
            c.execute("UPDATE songs SET status='failed',updated_at=? WHERE current_job_id IN (SELECT id FROM jobs WHERE status='running')", (now(),))
            c.execute("UPDATE jobs SET status='failed',stage='failed',finished_at=?,error_code='WORKER_INTERRUPTED',error_message='Worker stopped before completion; retry this song' WHERE status='running'", (now(),))
        self.songs.reconcile()
        self.readiness = preflight(self.config, gpu_access=self.config.gpu_provider == 'standalone')
        self.heartbeat()

    def release(self):
        if self.lock:
            self.lock.close()
            self.lock = None

    def heartbeat(self, jid=None):
        with self.db.connect(True) as c:
            c.execute('INSERT OR REPLACE INTO worker VALUES(1,?,?)', (now(),json.dumps(self.readiness)))
            if jid:
                c.execute('UPDATE jobs SET heartbeat_at=? WHERE id=? AND worker_token=?', (now(),jid,self.token))

    def claim(self):
        if not self.lock:
            raise RuntimeError('Worker lock required')
        with self.db.connect(True) as c:
            j = c.execute("SELECT j.*,s.owner FROM jobs j JOIN songs s ON s.id=j.song_id WHERE j.status='queued' ORDER BY j.created_at,j.id LIMIT 1").fetchone()
            if not j:
                return None
            c.execute("UPDATE jobs SET status='running',stage='separating',started_at=?,heartbeat_at=?,worker_token=? WHERE id=? AND status='queued'", (now(),now(),self.token,j['id']))
            c.execute("UPDATE songs SET status='processing',updated_at=? WHERE id=?", (now(),j['song_id']))
            return dict(j)

    def once(self):
        if getattr(self.pipeline, 'gpu_blocked', False):
            return False
        j = self.claim()
        if not j:
            return False
        song = self.songs.get(j['song_id'],owner=j['owner'])
        out = self.songs.storage.song(song['id']) / f'attempt-{j["id"]}'
        out.mkdir()
        previous_stage, stage_start, observed = None, time.monotonic(), {}
        def stage(value):
            nonlocal previous_stage, stage_start
            t = time.monotonic()
            if previous_stage:
                observed[previous_stage + '_seconds'] = t-stage_start
            previous_stage, stage_start = value, t
            with self.db.connect(True) as c:
                c.execute('UPDATE jobs SET stage=?,heartbeat_at=?,timings=? WHERE id=? AND worker_token=?', (value,now(),json.dumps(observed),j['id'],self.token))
        try:
            document, timings = self.pipeline.run(self.songs.storage.song(song['id'])/'source.wav',out,song['duration_seconds'],stage,lambda:self.heartbeat(j['id']))
            if self.stopping.is_set():
                raise InterruptedError()
            # Flush required files before publishing one DB generation pointer.
            for name in ('instrumental.wav','vocals.wav','lyrics.json','lyrics.raw.json','metadata.json'):
                with (out/name).open('rb') as f:
                    os.fsync(f.fileno())
            fd = os.open(out, os.O_DIRECTORY)
            os.fsync(fd)
            os.close(fd)
            with self.db.connect(True) as c:
                c.execute("UPDATE songs SET status='ready',generation=?,lyrics=?,lyrics_revision=1,updated_at=? WHERE id=?", (out.name,document,now(),song['id']))
                c.execute("UPDATE jobs SET status='completed',stage='completed',finished_at=?,timings=? WHERE id=?", (now(),json.dumps(timings),j['id']))
        except Exception as exc:
            try:
                self.pipeline.stop()
            except Exception:
                self.pipeline.gpu_blocked = True
                exc = GpuAccessError('GPU_RELEASE_FAILED')
            code = 'JOB_TIMEOUT' if isinstance(exc,TimeoutError) else 'WORKER_INTERRUPTED' if self.stopping.is_set() else 'PIPELINE_FAILED'
            message = {'JOB_TIMEOUT':'Processing exceeded its time limit. Retry with a shorter audio clip. Your original upload is preserved.','WORKER_INTERRUPTED':'OpenMic stopped before processing finished. Retry this song.','PIPELINE_FAILED':''}[code]
            if code == 'PIPELINE_FAILED':
                code, message = explain_failure(f'{type(exc).__name__}: {exc}\n{attempt_diagnostic(out)}', previous_stage)
            if isinstance(exc, GpuAccessError) and (not self.stopping.is_set() or exc.code == 'GPU_RELEASE_FAILED'):
                code, message = exc.code, str(exc)
            if getattr(self.pipeline, 'gpu_blocked', False):
                self.readiness = {**self.readiness, 'ready': False,
                                  'checks': {**self.readiness.get('checks', {}), 'gpu_access': False}}
                self.heartbeat(j['id'])
            # Private diagnostics may contain local paths, never returned by API.
            with (out/'private.log').open('a') as f:
                f.write(f'\n{type(exc).__name__}: {exc}\n')
            with self.db.connect(True) as c:
                c.execute("UPDATE jobs SET status='failed',stage='failed',finished_at=?,error_code=?,error_message=? WHERE id=?", (now(),code,message,j['id']))
                c.execute("UPDATE songs SET status='failed',updated_at=? WHERE id=?", (now(),song['id']))
        return True

    def run(self):
        self.acquire()
        def beat():
            while not self.stopping.wait(min(5,self.config.lease/3)):
                self.heartbeat()
        thread = threading.Thread(target=beat,daemon=True)
        thread.start()
        try:
            while not self.stopping.is_set():
                if not self.once():
                    self.stopping.wait(self.config.poll)
        finally:
            self.stopping.set()
            self.pipeline.stop()
            thread.join(timeout=10)
            with self.db.connect(True) as c:
                c.execute('DELETE FROM worker WHERE id=1')
            self.release()

def main():
    config=Config()
    if config.deployment_mode=='project_angel':
        from app.angel_worker import Worker as DelegationWorker
        worker=DelegationWorker(config)
    else:
        worker=Worker(config)
    def stop(*_):
        worker.stopping.set()
        if hasattr(worker,'pipeline'):worker.pipeline.stop()
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    try:
        worker.run()
    except WorkerAlreadyRunning as exc:
        import sys
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from None

if __name__ == '__main__':
    main()
