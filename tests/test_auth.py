"""Exercise account persistence, session revocation, CSRF and tenant isolation."""
import hashlib
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient
from google.auth.exceptions import TransportError

from app.config import Config
from app.db import DB
from app.main import create_app


@pytest.fixture
def accounts(config, monkeypatch):
    config.google_client_id = 'test-client.apps.googleusercontent.com'
    config.auth_required = True
    claims = {}
    def verify(token, request, audience):
        if token == 'bad':
            raise ValueError('bad token')
        if token == 'offline':
            raise TransportError('offline')
        return dict(claims)
    monkeypatch.setattr('app.auth.id_token.verify_oauth2_token', verify)
    with TestClient(create_app(config)) as client:
        yield client, claims


def login(client, claims, sub='alice', email=None, **extra):
    if client.cookies.get('openmic_session'):
        client.post('/auth/logout',headers={'X-CSRF-Token':client.cookies['csrf']})
    page = client.get('/')
    claims.clear()
    claims.update(sub=sub, email=email or f'{sub}@example.com', name=sub.title(),
                  email_verified=True, iss='https://accounts.google.com',
                  aud='test-client.apps.googleusercontent.com',
                  nonce=client.cookies['login_nonce'])
    claims.update(extra)
    csrf = client.cookies['csrf']
    assert 'google-signin' in page.text
    return client.post('/auth/google', json={'credential':'valid'}, headers={'X-CSRF-Token':csrf})


def test_new_returning_account_and_persistent_session(accounts, config):
    client, claims = accounts
    assert login(client, claims).status_code == 200
    first_cookie = client.cookies['openmic_session']
    assert client.get('/').url.path == '/app'
    assert client.get('/api/me').json()['email'] == 'alice@example.com'
    assert 'Alice' in client.get('/account').text
    assert '/app/upload' in client.get('/app').text
    with DB(config).connect() as c:
        user = dict(c.execute('SELECT * FROM users').fetchone())
        session = dict(c.execute('SELECT * FROM sessions').fetchone())
    assert session['token_hash'] == hashlib.sha256(first_cookie.encode()).hexdigest()
    assert first_cookie not in str(session)
    with TestClient(create_app(config)) as restarted:
        restarted.cookies.update(client.cookies)
        assert restarted.get('/api/me').json()['id'] == 'google:alice'
    assert login(client, claims, email='new@example.com').status_code == 200
    assert client.cookies['openmic_session'] != first_cookie
    with DB(config).connect() as c:
        users = c.execute('SELECT * FROM users').fetchall()
        assert len(users) == 1 and users[0]['created_at'] == user['created_at']
        assert users[0]['email'] == 'new@example.com'
        assert c.execute('SELECT COUNT(*) FROM sessions').fetchone()[0] == 1
    logged_out_cookie = client.cookies['openmic_session']
    assert client.post('/auth/logout', headers={'X-CSRF-Token':client.cookies['csrf']}).status_code == 200
    assert client.get('/api/me').status_code == 401
    for revoked in (first_cookie, logged_out_cookie):
        client.cookies.set('openmic_session', revoked)
        assert client.get('/api/me').status_code == 401


def test_csrf_nonce_and_bad_identity(accounts):
    client, claims = accounts
    client.get('/')
    assert client.post('/auth/google', json={'credential':'valid'}).status_code == 403
    assert login(client, claims, nonce='wrong').status_code == 401
    assert login(client, claims, email_verified=False).status_code == 401
    assert login(client, claims, aud='another-client').status_code == 401
    assert login(client, claims, iss='https://evil.test').status_code == 401
    client.get('/')
    headers = {'X-CSRF-Token':client.cookies['csrf']}
    assert client.post('/auth/google', json={'credential':'bad'}, headers=headers).status_code == 401
    assert client.post('/auth/google', json={'credential':'offline'}, headers=headers).status_code == 503
    assert client.post('/auth/google', content='invalid', headers=headers).status_code == 422
    assert login(client, claims).status_code == 200
    assert client.post('/auth/logout').status_code == 403
    assert client.post('/auth/logout', headers={'X-CSRF-Token':client.cookies['csrf'], 'Origin':'https://evil.test'}).status_code == 403


def test_account_and_song_isolation(accounts, wav, worker):
    client, claims = accounts
    assert client.get('/app', follow_redirects=False).status_code == 303
    assert client.get('/dev', follow_redirects=False).status_code == 303
    assert client.get('/api/songs').status_code == 401
    assert login(client, claims).status_code == 200
    csrf = {'X-CSRF-Token':client.cookies['csrf']}
    assert client.post('/api/songs',files={'file':('a.wav',wav)}).status_code == 403
    uploaded = client.post('/api/songs',files={'file':('a.wav',wav)}, headers=csrf).json()
    sid, jid = uploaded['song']['id'], uploaded['job']['id']
    worker.once()
    assert client.get(f'/app/songs/{sid}').status_code == 200
    assert client.get(f'/api/songs/{sid}/instrumental').status_code == 200
    assert client.get('/dev').status_code == 200
    assert '/dev/songs/'+sid in client.get('/dev').text
    lyric = client.get(f'/api/songs/{sid}/lyrics').json()
    assert client.put(f'/api/songs/{sid}/lyrics', json=lyric).status_code == 403
    assert client.put(f'/api/songs/{sid}/lyrics', json=lyric,headers=csrf).status_code == 200
    assert login(client, claims, 'bob').status_code == 200
    assert client.get('/api/songs').json()['total'] == 0
    assert sid not in client.get('/app').text
    for path in [f'/api/songs/{sid}', f'/api/jobs/{jid}', f'/api/songs/{sid}/lyrics',
                 f'/api/songs/{sid}/instrumental',f'/api/songs/{sid}/vocals',
                 f'/api/songs/{sid}/metadata', f'/app/songs/{sid}', f'/dev/songs/{sid}']:
        assert client.get(path).status_code == 404, path
    csrf = {'X-CSRF-Token':client.cookies['csrf']}
    assert client.delete(f'/api/songs/{sid}',headers=csrf).status_code == 404
    assert client.post(f'/app/songs/{sid}/retry',headers=csrf).status_code == 404
    assert client.delete(f'/dev/songs/{sid}',headers=csrf).status_code == 404


def test_expired_session_does_not_become_local(accounts, config):
    client, claims = accounts
    assert login(client, claims).status_code == 200
    with DB(config).connect(write=True) as c:
        c.execute('UPDATE sessions SET expires_at=?',(int(time.time())-1,))
    config.auth_required = False
    assert client.get('/api/songs').status_code == 401
    assert client.get('/app', follow_redirects=False).status_code == 303


def test_secure_cookies_and_bearer_access(accounts, config):
    client, claims = accounts
    config.secure_cookies = True
    result = login(client, claims)
    cookies = result.headers.get_list('set-cookie')
    assert all('Secure' in cookie and 'HttpOnly' in cookie and 'SameSite=lax' in cookie for cookie in cookies)
    assert client.get('/api/songs',headers={'Authorization':'Bearer valid'}).status_code == 200
    assert client.get('/api/songs',headers={'Authorization':'Bearer bad'}).status_code == 401


def test_legacy_database_owner_migration(tmp_path):
    database = tmp_path/'legacy.sqlite3'
    with sqlite3.connect(database) as c:
        c.execute('CREATE TABLE songs(id TEXT PRIMARY KEY,created_at TEXT)')
        c.execute("INSERT INTO songs VALUES('old','2026-01-01')")
    config = Config(data=tmp_path/'data',models=tmp_path/'models',db=database,pipeline='fake')
    db = DB(config)
    DB(config)
    with db.connect() as c:
        assert c.execute('SELECT owner FROM songs').fetchone()[0] == 'local'
        assert c.execute('SELECT COUNT(*) FROM users').fetchone()[0] == 0


def test_customer_workspace_without_dev_and_distinct_google_subjects(accounts, config):
    client, claims = accounts
    config.dev = False
    assert login(client, claims).status_code == 200
    assert client.get('/app').status_code == 200
    assert client.get('/dev').status_code == 404
    assert client.get('/account').status_code == 200
    assert login(client, claims, 'different-subject', email='alice@example.com').status_code == 200
    with DB(config).connect() as c:
        assert c.execute('SELECT COUNT(*) FROM users').fetchone()[0] == 2
