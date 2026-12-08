"""POSIX process identity and cleanup shared by the launcher and worker."""
import os
from pathlib import Path
import signal
import time
import psutil
from app.config import ROOT


def identity(pid, *, include_zombie=False):
    try:
        proc = psutil.Process(int(pid))
        if not include_zombie and proc.status() == psutil.STATUS_ZOMBIE:
            return None
        # Preserve old Linux marker compatibility.
        if Path('/proc').is_dir():
            start = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[19]
        else:
            start = str(proc.create_time())
        return {'pid': int(pid), 'start': start}
    except (psutil.Error, OSError, ValueError, IndexError):
        return None


def alive(record):
    return bool(record and identity(record['pid']) == {k: record[k] for k in ('pid', 'start')})


def command_matches(pid, modules):
    try:
        proc = psutil.Process(pid)
        args = proc.cmdline()
        return (Path(proc.cwd()).resolve() == ROOT and len(args) > 2
                and Path(args[0]).name.lower().startswith('python')
                and args[1] == '-m' and args[2] in modules)
    except (psutil.Error, OSError):
        return False


def group_active(pgid):
    for proc in psutil.process_iter(['pid', 'status']):
        try:
            if proc.info['status'] != psutil.STATUS_ZOMBIE and os.getpgid(proc.pid) == pgid:
                return True
        except (ProcessLookupError, PermissionError, psutil.Error):
            continue
    return False


def stop_group(record, *, owned=False):
    """Only signal a verified inference session; surviving descendants keep its PGID."""
    pid = int(record['pid'])
    if pid <= 1:
        raise RuntimeError('Invalid inference process identity')
    current = identity(pid, include_zombie=True)
    expected = {k: record[k] for k in ('pid', 'start')}
    if current and current != expected:
        raise RuntimeError('Inference PID identity changed; refusing to signal')
    if alive(record) and ((not owned and not command_matches(pid, {'demucs', 'app.transcribe'})) or os.getpgid(pid) != pid):
        raise RuntimeError('Unrecognized inference child; refusing to signal')
    # If the leader has gone, an extant group cannot have been reused while its
    # descendants survive. Verify their working directory before recovery signals.
    if not current:
        for proc in psutil.process_iter(['pid', 'status']):
            try:
                if os.getpgid(proc.pid) == pid and proc.status() != psutil.STATUS_ZOMBIE:
                    if Path(proc.cwd()).resolve() != ROOT:
                        raise RuntimeError('Unrecognized inference descendant')
            except (psutil.NoSuchProcess, ProcessLookupError):
                continue
    for sig in (signal.SIGTERM, signal.SIGKILL):
        if not group_active(pid):
            return
        if identity(pid, include_zombie=True) not in (None, expected):
            raise RuntimeError('Inference PID identity changed')
        try:
            os.killpg(pid, sig)
        except ProcessLookupError:
            return
        until = time.monotonic() + 5
        while group_active(pid) and time.monotonic() < until:
            time.sleep(.05)
    if group_active(pid):
        raise RuntimeError('Inference process group has not stopped')
