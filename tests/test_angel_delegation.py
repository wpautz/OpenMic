import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4
import pytest
from app.config import Config
from app.db import DB,now
from app.services.songs import Songs
from app.services.angel import Delegator,Results


@pytest.fixture
def app_state(tmp_path):
    cfg=Config(data=tmp_path/'data',models=tmp_path/'models',auth_required=False)
    cfg.data.mkdir();cfg.models.mkdir()
    db=DB(cfg);songs=Songs(cfg,db)
    song,job=str(uuid4()),str(uuid4())
    with db.connect(True) as c:
        c.execute("INSERT INTO songs(id,owner,title,original_filename,duration_seconds,created_at,updated_at,status) VALUES(?,'local','Fixture','fixture.wav',10,?,?,'queued')",(song,now(),now()))
        c.execute("INSERT INTO jobs(id,song_id,status,stage,created_at,attempt) VALUES(?,?,'queued','queued',?,1)",(job,song,now()))
    songs.storage.song(song).mkdir()
    return cfg,db,songs,song,job


class City:
    def __init__(self):self.keys=[];self.state='pending';self.id=str(uuid4());self.attempt=str(uuid4());self.job=None
    def call(self,op,**args):
        if op=='request':self.keys.append(args['idempotency_key']);self.job=args['job_ref']
        return dict(id=self.id,state=self.state,job_ref=self.job,attempt_id=self.attempt)


def test_dispatcher_outbox_survives_recreation_without_duplicate_submission(app_state):
    cfg,db,songs,song,job=app_state;city=City()
    assert Delegator(cfg,db,city).once()
    assert Delegator(cfg,db,city).once()
    assert city.keys==[job]
    assert songs.job(job)['status']=='queued'
    city.state='expired';Delegator(cfg,db,city).once()
    assert songs.job(job)['status']=='failed'
    assert songs.storage.song(song).is_dir()


def test_claim_cannot_replay_an_uncertain_attempt(app_state):
    cfg,db,songs,song,job=app_state;city=City();Delegator(cfg,db,city).once();city.state='processing'
    results=Results(cfg,db,songs,city)
    body=dict(request_id=city.id,attempt_id=city.attempt,job_id=job)
    one=results.call('claim',body);two=results.call('claim',body)
    assert one['new_attempt'] and not two['new_attempt']
    assert one['output_directory']==two['output_directory']


def test_unknown_or_wrong_attempt_is_denied(app_state):
    from app.services.storage import Problem
    cfg,db,songs,song,job=app_state;city=City();Delegator(cfg,db,city).once();city.state='processing'
    results=Results(cfg,db,songs,city)
    with pytest.raises(Problem):results.call('claim',dict(request_id=city.id,attempt_id='wrong',job_id=job))
    with pytest.raises(Problem):results.call('claim',dict(request_id=city.id,attempt_id=city.attempt,job_id=str(uuid4())))


def test_project_mode_imports_no_frameworks_and_does_not_construct_gpu_provider(tmp_path):
    env=dict(os.environ,OPENMIC_CITY_HALL_TOKEN='fixture',OPENMIC_SERVICE_TOKEN='fixture',OPENMIC_DEPLOYMENT_MODE='project_angel')
    code='from app.angel_worker import Worker; import sys; assert not any(n in sys.modules for n in ("torch","ctranslate2","faster_whisper","demucs")); print("CPU-only")'
    p=subprocess.run([sys.executable,'-c',code],env=env,capture_output=True,text=True)
    assert p.returncode==0,p.stderr


def test_project_mode_rejects_missing_credentials(monkeypatch):
    monkeypatch.delenv('OPENMIC_CITY_HALL_TOKEN',raising=False)
    with pytest.raises(ValueError,match='credentials'):Config(deployment_mode='project_angel',auth_required=False)


def test_revoked_application_grant_is_an_explicit_job_failure(app_state):
    MunicipalError = pytest.importorskip("angel_openmic.municipal", reason="Optional Project Angel adapter is not installed").MunicipalError
    cfg,db,songs,song,job=app_state
    class Refused:
        def call(self,*a,**kw):raise MunicipalError(403)
    Delegator(cfg,db,Refused()).once()
    result=songs.job(job)
    assert result['status']=='failed' and 'application grant' in result['error']['message']


def test_unsent_outbox_has_a_deadline_even_when_city_is_unavailable(app_state):
    cfg,db,songs,song,job=app_state
    with db.connect(True) as c:c.execute("UPDATE jobs SET created_at='2020-01-01T00:00:00Z' WHERE id=?",(job,))
    class Offline:
        def call(self,*a,**kw):raise AssertionError('Expired job must not be submitted')
    Delegator(cfg,db,Offline()).once()
    assert songs.job(job)['status']=='failed'
