"""Google identities and revocable, opaque browser sessions."""
import asyncio
import hashlib
import secrets
import time
from dataclasses import dataclass

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from google.auth.exceptions import GoogleAuthError, TransportError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token

from app.db import now
from app.services.storage import Problem

bearer = HTTPBearer(auto_error=False)
SESSION_COOKIE = 'openmic_session'


@dataclass(frozen=True)
class AuthenticatedUser:
    subject: str
    email: str | None = None
    name: str | None = None


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


async def verify_google(config, credential):
    if not config.google_client_id:
        raise Problem(503, 'GOOGLE_NOT_CONFIGURED', 'Google sign-in is not configured yet')
    try:
        claims = await asyncio.to_thread(
            id_token.verify_oauth2_token, credential, GoogleRequest(), config.google_client_id
        )
    except TransportError:
        raise Problem(503, 'GOOGLE_UNAVAILABLE', 'Google sign-in is temporarily unavailable. Please try again.')
    except (ValueError, GoogleAuthError):
        raise Problem(401, 'INVALID_TOKEN', 'Google sign-in expired or could not be verified. Please sign in again.')
    if (not isinstance(claims.get('sub'), str) or not claims['sub']
            or claims.get('email_verified') is not True
            or not isinstance(claims.get('email'), str) or not claims['email']
            or claims.get('iss') not in ('accounts.google.com', 'https://accounts.google.com')
            or claims.get('aud') != config.google_client_id
            or claims.get('azp', config.google_client_id) != config.google_client_id):
        raise Problem(401, 'INVALID_TOKEN', 'A verified Google account is required')
    return claims


def save_user(db, claims):
    # Google subject is stable; email addresses can change and are not identity keys.
    subject = 'google:' + claims['sub']
    timestamp = now()
    name = claims.get('name') or claims['email']
    with db.connect(write=True) as c:
        c.execute('''INSERT INTO users(id,google_sub,email,name,created_at,last_login_at)
                     VALUES(?,?,?,?,?,?) ON CONFLICT(google_sub) DO UPDATE SET
                     email=excluded.email,name=excluded.name,last_login_at=excluded.last_login_at''',
                  (subject, claims['sub'], claims['email'], name, timestamp, timestamp))
    return AuthenticatedUser(subject, claims['email'], name)


def session_record(request):
    token = request.cookies.get(SESSION_COOKIE)
    if not token or len(token) > 128:
        return None
    with request.app.state.db.connect() as c:
        return c.execute('''SELECT u.*,s.csrf_token FROM sessions s JOIN users u ON u.id=s.user_id
                            WHERE s.token_hash=? AND s.expires_at>?''',
                         (token_hash(token), int(time.time()))).fetchone()


def browser_user(request):
    record = session_record(request)
    return AuthenticatedUser(record['id'], record['email'], record['name']) if record else None


def require_account(request: Request):
    user = browser_user(request)
    if not user:
        raise Problem(401, 'AUTH_REQUIRED', 'Sign in with Google to continue')
    return user


def check_csrf(request, expected=None):
    cookie = request.cookies.get('csrf', '')
    supplied = request.headers.get('x-csrf-token', '')
    if (not cookie or not supplied or not secrets.compare_digest(cookie.encode(), supplied.encode())
            or expected is not None and not secrets.compare_digest(cookie.encode(), expected.encode())):
        raise Problem(403, 'CSRF_REJECTED', 'Reload the page and try again')


def start_session(request, response, user):
    config, db = request.app.state.config, request.app.state.db
    token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    expires = int(time.time()) + config.session_seconds
    with db.connect(write=True) as c:
        c.execute('DELETE FROM sessions WHERE expires_at<=?', (int(time.time()),))
        old = request.cookies.get(SESSION_COOKIE)
        if old:
            c.execute('DELETE FROM sessions WHERE token_hash=?', (token_hash(old),))
        c.execute('INSERT INTO sessions VALUES(?,?,?,?,?)',
                  (token_hash(token), user.subject, csrf, now(), expires))
    options = dict(httponly=True, secure=config.secure_cookies, samesite='lax', path='/', max_age=config.session_seconds)
    response.set_cookie(SESSION_COOKIE, token, **options)
    response.set_cookie('csrf', csrf, **options)
    response.delete_cookie('login_nonce', secure=config.secure_cookies, httponly=True, samesite='lax')


async def require_user(request: Request, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if credentials:
        claims = await verify_google(request.app.state.config, credentials.credentials)
        return save_user(request.app.state.db, claims)
    user = browser_user(request)
    if user:
        return user
    # An expired browser must not silently fall back into the local library.
    if not request.app.state.config.auth_required and not request.cookies.get(SESSION_COOKIE):
        return AuthenticatedUser(subject='local')
    raise Problem(401, 'AUTH_REQUIRED', 'Sign in with Google to continue')


def require_console_user(request: Request):
    if request.url.path.startswith('/app') or request.app.state.config.auth_required or request.cookies.get(SESSION_COOKIE):
        return require_account(request)
    return AuthenticatedUser(subject='local')
