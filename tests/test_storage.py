import fcntl
from uuid import uuid4
import pytest
from app.db import DB
from app.services.songs import Songs
from app.services.storage import Problem

def test_symlink_guard(config,tmp_path):
    s=Songs(config,DB(config));sid=str(uuid4());outside=tmp_path/'outside';outside.mkdir()
    (s.storage.root/sid).symlink_to(outside,target_is_directory=True)
    with pytest.raises(Problem):s.storage.song(sid)
    assert outside.exists()

def test_orphan_upload_reconciliation(config):
    s=Songs(config,DB(config));sid=str(uuid4());p=s.storage.song(sid);p.mkdir();(p/'upload.part').write_bytes(b'incomplete')
    with (p/'.uploading').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        s.reconcile();assert p.exists()
    s.reconcile();assert not p.exists()

def test_delete_cleanup_resumes(client,wav,worker,config,monkeypatch):
    from conftest import upload
    a=upload(client,wav);worker.once();sid=a['song']['id']
    songs=client.app.state.songs
    def crash(_):raise OSError('simulated deletion interruption')
    with monkeypatch.context() as m:
        m.setattr(songs.storage,'remove',crash)
        with pytest.raises(OSError):songs.delete(sid)
    songs.reconcile()
    assert client.get('/api/songs/'+sid).status_code==404
    assert not (config.data/'songs'/sid).exists()
