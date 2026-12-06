import asyncio

from dataclasses import dataclass

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2 import id_token

from app.services.storage import Problem


bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthenticatedUser:
    subject: str
    email: str | None = None
    name: str | None = None


async def require_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
):
    config = request.app.state.config

    if not config.auth_required:
        return AuthenticatedUser(subject='local')

    if not credentials or credentials.scheme.lower() != 'bearer':
        raise Problem(
            401,
            'AUTH_REQUIRED',
            'Sign in with Google to continue'
        )

    try:
        claims = await asyncio.to_thread(
            id_token.verify_oauth2_token,
            credentials.credentials,
            GoogleRequest(),
            config.google_client_id
        )
    except (ValueError, GoogleAuthError):
        raise Problem(
            401,
            'INVALID_TOKEN',
            'Google sign-in token is invalid or expired'
        )

    subject = claims.get('sub')

    if not subject:
        raise Problem(
            401,
            'INVALID_TOKEN',
            'Google sign-in token is missing an account identifier'
        )

    return AuthenticatedUser(
        subject=f'google:{subject}',
        email=claims.get('email'),
        name=claims.get('name')
    )
