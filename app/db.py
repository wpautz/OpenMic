import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

def now():
    return datetime.now(timezone.utc).isoformat().replace('+00:00', 'Z')

class DB:
    def __init__(self, config):
        self.path = config.db
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as c:
            c.executescript('''
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS schema_version(version INTEGER NOT NULL);
            INSERT INTO schema_version SELECT 1 WHERE NOT EXISTS(SELECT 1 FROM schema_version);
            CREATE TABLE IF NOT EXISTS songs(
              id TEXT PRIMARY KEY, owner TEXT NOT NULL DEFAULT 'local', title TEXT NOT NULL,
              original_filename TEXT NOT NULL, duration_seconds REAL, created_at TEXT, updated_at TEXT,
              status TEXT, current_job_id TEXT, lyrics_revision INTEGER DEFAULT 0,
              lyrics TEXT, generation TEXT, deleting INTEGER DEFAULT 0);
              CREATE INDEX IF NOT EXISTS songs_owner
              ON songs(owner, created_at);
            CREATE TABLE IF NOT EXISTS jobs(
              id TEXT PRIMARY KEY, song_id TEXT REFERENCES songs(id) ON DELETE CASCADE,
              status TEXT, stage TEXT, created_at TEXT, started_at TEXT, finished_at TEXT,
              attempt INTEGER, heartbeat_at TEXT, worker_token TEXT, error_code TEXT, error_message TEXT,
              timings TEXT DEFAULT '{}');
            CREATE INDEX IF NOT EXISTS pending ON jobs(status,created_at);
            CREATE INDEX IF NOT EXISTS song_jobs ON jobs(song_id);
            CREATE TABLE IF NOT EXISTS worker(id INTEGER PRIMARY KEY, heartbeat_at TEXT, readiness TEXT);
            ''')
            if c.execute('SELECT version FROM schema_version').fetchone()[0] != 1:
                raise RuntimeError('Unsupported database schema')

    @contextmanager
    def connect(self, write=False):
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')
        c.execute('PRAGMA busy_timeout=10000')
        try:
            if write:
                c.execute('BEGIN IMMEDIATE')
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise
        finally:
            c.close()
