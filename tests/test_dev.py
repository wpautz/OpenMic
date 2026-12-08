from fastapi.testclient import TestClient
from app.main import create_app
from conftest import upload

def test_dev_and_csrf(client,wav,worker):
    assert client.get('/dev').status_code==200
    token=client.cookies['csrf']
    assert client.post('/dev/upload',files={'file':('demo.wav',wav)},data={'rights':'yes'}).status_code==403
    r=client.post('/dev/upload',headers={'X-CSRF-Token':token},files={'file':('demo.wav',wav)},data={'rights':'yes','title':'Console track'})
    assert r.status_code==200 and 'Console track' in r.text
    worker.once()
    sid=client.get('/api/songs').json()['items'][0]['id']
    page=client.get('/dev/songs/'+sid)
    assert page.status_code==200
    assert page.headers['cache-control']=='no-store'
    for removed in ('MAKE IT SINGABLE','Preview follows the playing audio','Private local developer instance','Revision 1'):
        assert removed not in page.text
    assert 'unsaved-dialog' in page.text
    assert client.delete('/dev/songs/'+sid,headers={'X-CSRF-Token':token}).status_code==200

def test_disabled(config):
    config.dev=False
    with TestClient(create_app(config)) as c:
        assert c.get('/dev').status_code==404
        assert c.post('/dev/upload').status_code==404

def test_origin_and_cors(client,wav):
    assert client.post('/api/songs',headers={'Origin':'https://evil.test'},files={'file':('x.wav',wav)}).status_code==403
    r=client.options('/api/songs',headers={'Origin':'https://evil.test','Access-Control-Request-Method':'POST'})
    assert 'access-control-allow-origin' not in r.headers
    assert client.get('/api/health').status_code==503

def test_allowed_cors(config,wav):
    config.origins=['http://localhost:5173']
    with TestClient(create_app(config)) as c:
        r=c.post('/api/songs',headers={'Origin':config.origins[0]},files={'file':('x.wav',wav)})
        assert r.status_code==202
        assert r.headers['access-control-allow-origin']==config.origins[0]

def test_dev_retry(client,wav,worker):
    a=upload(client,wav)
    def fail(*args):raise RuntimeError('controlled fake failure')
    worker.pipeline.run=fail;worker.once()
    client.get('/dev');token=client.cookies['csrf']
    r=client.post('/dev/songs/'+a['song']['id']+'/retry',headers={'X-CSRF-Token':token})
    assert r.status_code==200 and 'queued' in r.text
