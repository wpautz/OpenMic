import json
from uuid import uuid4
from fastapi.testclient import TestClient
from app.main import create_app
from conftest import upload

def test_upload_and_duplicate(client,wav):
    a,b=upload(client,wav),upload(client,wav)
    assert a['song']['id']!=b['song']['id']
    assert client.get('/api/songs').json()['total']==2
    assert a['song']['artifacts'] is None
    assert client.delete('/api/songs/'+a['song']['id']).status_code==409
    assert client.get('/api/songs/'+a['song']['id']+'/instrumental').status_code==409

def test_bad_inputs(client,wav,config):
    assert client.post('/api/songs',files={'file':('bad.wav',b'bad')}).status_code==415
    assert client.get('/api/songs/nonsense').status_code==422
    assert client.get('/api/songs/'+str(uuid4())).status_code==404
    config.max_bytes=10
    assert client.post('/api/songs',files={'file':('big.wav',wav)}).status_code==413

def test_range_and_deletion(client,wav,worker,config):
    a,b=upload(client,wav,'../../evil.wav'),upload(client,wav)
    assert a['song']['original_filename']=='evil.wav'
    worker.once()
    sid=a['song']['id']; path='/api/songs/'+sid
    assert client.get(path).json()['status']=='ready'
    r=client.get(path+'/instrumental',headers={'Range':'bytes=0-15'})
    assert r.status_code==206 and r.content==wav[:16]
    assert r.headers['content-range'].startswith('bytes 0-15/')
    assert client.get(path+'/instrumental',headers={'Range':'bytes=999999-'}).status_code==416
    assert client.delete(path).status_code==204
    assert not (config.data/'songs'/sid).exists()
    assert (config.data/'songs'/b['song']['id']).exists()

def test_restart(client,wav,worker,config):
    a=upload(client,wav);worker.once();b=upload(client,wav)
    with TestClient(create_app(config)) as again:
        assert again.get('/api/songs/'+a['song']['id']).json()['status']=='ready'
        assert again.get('/api/jobs/'+b['job']['id']).json()['status']=='queued'

def test_api_no_paths(client,wav,worker,config):
    a=upload(client,wav);worker.once()
    for path in ('/api/songs','/api/songs/'+a['song']['id'],'/api/jobs/'+a['job']['id'],'/api/songs/'+a['song']['id']+'/metadata'):
        assert str(config.data) not in client.get(path).text
