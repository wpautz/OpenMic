import io
import wave
import pytest
from fastapi.testclient import TestClient
from app.config import Config
from app.main import create_app
from app.worker import Worker

@pytest.fixture
def wav():
    b=io.BytesIO()
    with wave.open(b,'wb') as w:
        w.setparams((1,2,16000,0,'NONE','not compressed'))
        w.writeframes(b'\0\0'*16000)
    return b.getvalue()

@pytest.fixture
def config(tmp_path):
    return Config(data=tmp_path/'data',models=tmp_path/'models',pipeline='fake')

@pytest.fixture
def client(config):
    with TestClient(create_app(config)) as c:
        yield c

@pytest.fixture
def worker(config):
    w=Worker(config)
    w.acquire()
    yield w
    w.release()

def upload(client,wav,name='demo.wav'):
    r=client.post('/api/songs',files={'file':(name,wav,'audio/wav')})
    assert r.status_code==202,r.text
    return r.json()
