import fcntl
import socket
from app.startup import check


def test_clean_start(config):
    with socket.socket() as s:
        s.bind(('127.0.0.1',0))
        config.port=s.getsockname()[1]
    assert check(config)==(0,'')


def test_busy_port(config):
    with socket.socket() as s:
        s.bind(('127.0.0.1',0));s.listen()
        config.port=s.getsockname()[1]
        code,message=check(config)
    assert code==1 and 'already in use' in message


def test_busy_worker(config,monkeypatch):
    config.data.mkdir()
    with (config.data/'worker.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        def unavailable(*args,**kwargs):raise OSError('offline')
        monkeypatch.setattr('urllib.request.OpenerDirector.open',unavailable)
        code,message=check(config)
    assert code==1 and 'worker already owns' in message


def test_healthy_existing_worker(config,monkeypatch):
    import io
    config.data.mkdir()
    with (config.data/'worker.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        monkeypatch.setattr('urllib.request.OpenerDirector.open',lambda *a,**k:io.BytesIO(b'{"status":"ready","worker_online":true}'))
        code,message=check(config)
    assert code==10 and 'already running' in message and '/dev' in message
