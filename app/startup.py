"""Read-only startup checks; never stops or replaces an existing process."""
import fcntl
import json
import socket
import sys
import urllib.request
from app.config import Config


def check(config):
    url = f'http://{config.host}:{config.port}'
    lock_path = config.data / 'worker.lock'
    busy = False
    if lock_path.exists():
        with lock_path.open('a+') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                busy = True
    if busy:
        try:
            # Ignore proxy settings for this local readiness check.
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with opener.open(url + '/api/health', timeout=2) as response:
                health = json.load(response)
            if health.get('status') == 'ready' and health.get('worker_online'):
                return 10, f'OpenMic is already running. Open {url}/dev (API docs: {url}/docs). No additional processes started.'
        except (OSError, ValueError):
            pass
        return 1, 'An OpenMic worker already owns this data directory. Check its existing terminal before starting another instance; no processes were stopped.'
    try:
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((config.host, config.port))
    except OSError:
        return 1, f'Cannot bind {url}: address unavailable or already in use. Check the existing server or choose OPENMIC_PORT; no processes were stopped.'
    return 0, ''


def main():
    code, message = check(Config())
    if message:
        print(message, file=sys.stdout if code == 10 else sys.stderr)
    raise SystemExit(code)


if __name__ == '__main__':
    main()
