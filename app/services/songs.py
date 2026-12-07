from collections import defaultdict, deque
import json
import fcntl
import os
import asyncio
import shutil
from pathlib import Path
from uuid import uuid4
from app.db import now
from app.schemas import Lyrics
from app.services.storage import Storage, Problem, identifier
from app.services.failures import explain_failure, attempt_diagnostic

class Songs:

    def __init__(self, config, db):
        self.config, self.db, self.storage = config, db, Storage(config)

    def get(self, sid, owner='local'):
        with self.db.connect() as c:
            r = c.execute(
                'SELECT * FROM songs WHERE id=? AND owner=? AND deleting=0',
                (identifier(sid), owner)
            ).fetchone()
        if not r:
            raise Problem(404, 'NOT_FOUND', 'Song not found')
        return dict(r)

    def public(self, s):
        result = {k: s[k] for k in ('id', 'title', 'original_filename', 'duration_seconds', 'created_at', 'updated_at', 'status', 'current_job_id', 'lyrics_revision')}
        result['artifacts'] = {x: f'/api/songs/{s["id"]}/{x}' for x in ('instrumental', 'vocals', 'lyrics', 'metadata')} if s['status'] == 'ready' else None
        return result

    def listing(self, limit=50, offset=0, owner='local'):
        with self.db.connect() as c:
            rows = c.execute(
                'SELECT * FROM songs WHERE owner=? AND deleting=0 ORDER BY created_at DESC LIMIT ? OFFSET ?',
                (owner, limit, offset)
            ).fetchall()

            total = c.execute(
                'SELECT COUNT(*) FROM songs WHERE owner=? AND deleting=0',
                (owner,)
            ).fetchone()[0]

        return {'items': [self.public(dict(r)) for r in rows], 'total': total}

    def job(self, jid, owner='local'):
        with self.db.connect() as c:
           r = c.execute('SELECT j.*,s.title,s.original_filename FROM jobs j JOIN songs s ON s.id=j.song_id WHERE j.id=? AND s.owner=? AND s.deleting=0', (identifier(jid), owner)).fetchone()
        if not r:
            raise Problem(404, 'NOT_FOUND', 'Job not found')
        d = dict(r)
        d['error'] = {'code': d['error_code'], 'message': d['error_message']} if d['error_code'] else None
        if d['error_code'] == 'PIPELINE_FAILED':
            code, message = explain_failure(attempt_diagnostic(self.storage.song(d['song_id']) / f'attempt-{d["id"]}'))
            d['error'] = {'code': code, 'message': message}
        d['stage_timings'] = json.loads(d.pop('timings'))
        for k in ('error_code', 'error_message', 'worker_token'):
            d.pop(k)
        return d

    def enqueue(self, c, sid, attempt):
        jid, t = str(uuid4()), now()
        c.execute('INSERT INTO jobs(id,song_id,status,stage,created_at,attempt) VALUES(?,?,?,?,?,?)', (jid, sid, 'queued', 'queued', t, attempt))
        c.execute('UPDATE songs SET status=?,current_job_id=?,updated_at=? WHERE id=?', ('queued', jid, t, sid))
        return jid

    async def upload(self, file, title, owner='local'):
        filename = (file.filename or 'audio.wav').replace('\\', '/').split('/')[-1][:200]
        title = (title or Path(filename).stem).strip()
        if not title or len(title) > 200:
            raise Problem(422, 'INVALID_TITLE', 'Title must be 1–200 characters')
        sid = str(uuid4())
        directory = self.storage.song(sid)
        directory.mkdir()
        upload_lock = (directory / '.uploading').open('w')
        fcntl.flock(upload_lock, fcntl.LOCK_EX)
        try:
            size = 0
            with (directory / 'upload.part').open('xb') as f:
                while chunk := await file.read(1024*1024):
                    size += len(chunk)
                    if size > self.config.max_bytes:
                        raise Problem(413, 'UPLOAD_TOO_LARGE', 'Upload exceeds configured size limit')
                    if shutil.disk_usage(directory).free < len(chunk) + 16*1024**2:
                        raise Problem(503, 'STORAGE_FULL', 'Insufficient local disk space')
                    f.write(chunk)
                f.flush()
                os.fsync(f.fileno())
            duration = await asyncio.to_thread(self.storage.validate, directory / 'upload.part')
            (directory / 'upload.part').rename(directory / 'source.wav')
            with self.db.connect(True) as c:
                t = now()
                c.execute('INSERT INTO songs(id,owner,title,original_filename,duration_seconds,created_at,updated_at,status) VALUES(?,?,?,?,?,?,?,?)', (sid,owner,title,filename,duration,t,t,'queued'))
                jid = self.enqueue(c, sid, 1)
            (directory / '.uploading').unlink(missing_ok=True)
            return {'song': self.public(self.get(sid, owner)), 'job': self.job(jid, owner)}
        except BaseException:
            self.storage.remove(sid)
            raise
        finally:
            upload_lock.close()
            await file.close()

    def retry(self, sid, owner='local'):
        self.get(sid, owner)
        with self.db.connect(True) as c:
            s = c.execute('SELECT * FROM songs WHERE id=? AND owner=?', (identifier(sid), owner)).fetchone()
            if s['status'] != 'failed' or s['deleting']:
                raise Problem(409, 'INVALID_STATE', 'Only failed songs can be retried')
            attempt = c.execute('SELECT MAX(attempt) FROM jobs WHERE song_id=?', (identifier(sid),)).fetchone()[0] + 1
            jid = self.enqueue(c, identifier(sid), attempt)
        return {'song': self.public(self.get(sid, owner)), 'job': self.job(jid, owner)}

    def ready(self, sid, owner='local'):
        s = self.get(sid, owner)
        if s['status'] != 'ready':
            raise Problem(409, 'NOT_READY', 'Song artifacts are not ready')
        return s

    def lyrics(self, sid, owner='local'):
        return json.loads(self.ready(sid, owner)['lyrics'])

    def edit(self, sid, incoming, owner='local'):
        self.ready(sid, owner)
        with self.db.connect(True) as c:
            s = dict(c.execute('SELECT * FROM songs WHERE id=? AND owner=?', (identifier(sid),owner)).fetchone())
            if s['status'] != 'ready' or s['deleting']:
                raise Problem(409, 'INVALID_STATE', 'Song unavailable')
            if incoming.revision != s['lyrics_revision']:
                raise Problem(409, 'REVISION_CONFLICT', 'Reload the current lyrics before saving', {'current_revision': s['lyrics_revision']})
            if abs(incoming.duration - s['duration_seconds']) > .001:
                raise Problem(422, 'INVALID_DURATION', 'Preserve the canonical audio duration')
            # Match actual words across phrase moves and index changes. Whitespace
            # belongs to display formatting, not recognition confidence.
            confidence = defaultdict(deque)
            for segment in json.loads(s['lyrics'])['segments']:
                for word in segment['words']:
                    confidence[(word['text'].strip(), word['start'], word['end'])].append(word.get('probability'))
            for segment in incoming.segments:
                for word in segment.words:
                    matches = confidence[(word.text.strip(), word.start, word.end)]
                    word.probability = matches.popleft() if matches else None
            incoming.revision += 1
            document = incoming.model_dump_json()
            # SQLite is authoritative; downloads are generated from this same revision.
            c.execute('UPDATE songs SET lyrics=?,lyrics_revision=?,updated_at=? WHERE id=? AND owner=?', (document,incoming.revision,now(),identifier(sid),owner))
        return json.loads(document)

    def delete(self, sid, owner='local'):
        self.get(sid, owner)
        with self.db.connect(True) as c:
            s = c.execute('SELECT status FROM songs WHERE id=? AND owner=?', (identifier(sid),owner)).fetchone()
            if s['status'] in ('queued', 'processing'):
                raise Problem(409, 'ACTIVE_JOB', 'Wait for processing to finish before deleting')
            c.execute('UPDATE songs SET deleting=1 WHERE id=? AND owner=?', (identifier(sid),owner))
        self.storage.remove(identifier(sid))
        with self.db.connect(True) as c:
            c.execute('DELETE FROM songs WHERE id=? AND owner=? AND deleting=1', (identifier(sid),owner))

    def reconcile(self):
        with self.db.connect() as c:
            deleted = [r[0] for r in c.execute('SELECT id FROM songs WHERE deleting=1')]
        for sid in deleted:
            self.storage.remove(sid)
            with self.db.connect(True) as c:
                c.execute('DELETE FROM songs WHERE id=? AND deleting=1', (sid,))
        for marker in self.storage.root.glob('*/.uploading'):
            if marker.is_symlink() or marker.parent.is_symlink():
                continue
            with marker.open('r') as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                with self.db.connect() as c:
                    registered = c.execute('SELECT 1 FROM songs WHERE id=?', (marker.parent.name,)).fetchone()
                if not registered:
                    self.storage.remove(marker.parent.name)
                else:
                    marker.unlink(missing_ok=True)
