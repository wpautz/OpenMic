from concurrent.futures import ThreadPoolExecutor
import pytest
from app.worker import Worker
from conftest import upload

def test_single_lock(worker,config):
    with pytest.raises(RuntimeError):
        Worker(config).acquire()

def test_atomic_claim(client,wav,worker):
    upload(client,wav)
    with ThreadPoolExecutor(2) as pool:
        results=list(pool.map(lambda _:worker.claim(),range(2)))
    assert sum(r is not None for r in results)==1

def test_fail_retry_recovery(client,wav,worker,config):
    a=upload(client,wav)
    worker.claim();worker.release()
    recovered=Worker(config);recovered.acquire()
    assert client.get('/api/jobs/'+a['job']['id']).json()['error']['code']=='WORKER_INTERRUPTED'
    r=client.post('/api/songs/'+a['song']['id']+'/retry')
    assert r.status_code==202 and r.json()['job']['attempt']==2
    assert client.post('/api/songs/'+a['song']['id']+'/retry').status_code==409
    recovered.once();recovered.release()
    assert client.get('/api/songs/'+a['song']['id']).json()['status']=='ready'

@pytest.mark.parametrize('error,code',[(RuntimeError('private /secret'),'PIPELINE_FAILED'),(TimeoutError(),'JOB_TIMEOUT')])
def test_stage_failure(client,wav,worker,error,code):
    a=upload(client,wav)
    def fail(*args):
        args[3]('transcribing')
        raise error
    worker.pipeline.run=fail
    worker.once()
    j=client.get('/api/jobs/'+a['job']['id']).json()
    assert j['status']=='failed' and j['error']['code']==code
    assert '/secret' not in str(j)

def test_child_timeout_reaped(config,tmp_path):
    import sys,time
    from app.services.pipeline import Pipeline
    p=Pipeline(config)
    with pytest.raises(TimeoutError):
        p.run_child([sys.executable,'-c','import time; time.sleep(30)'],tmp_path,time.monotonic()+.1,lambda:None)
    assert p.child is None
    assert not (tmp_path/'child.json').exists()
