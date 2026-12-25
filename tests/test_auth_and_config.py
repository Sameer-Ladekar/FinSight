"""Login passes (JWTs) and the CORS setting. No database: we only test the checking part."""

import time

import jwt

from finsight.config import parse_origins
from finsight.users import AUDIENCE, ISSUER, optional_user, read_token

SECRET = "test-secret-for-pytest-only-0123456789"     # the same value conftest.py puts in AUTH_API_SECRET


def make_token(secret=SECRET, audience=AUDIENCE, expires_in=300):
    # Make a pass the same way the website does (frontend/app/api/token/route.ts).
    now = int(time.time())
    claims = {"sub": "test@example.com", "name": "Test", "iss": ISSUER, "aud": audience,
              "iat": now, "exp": now + expires_in}
    return jwt.encode(claims, secret, algorithm="HS256")


def test_valid_token_gives_the_user():
    assert read_token(make_token()) == {"email": "test@example.com", "name": "Test"}


def test_expired_token_is_rejected():
    assert read_token(make_token(expires_in=-10)) is None


def test_wrong_audience_is_rejected():
    assert read_token(make_token(audience="someone-else")) is None


def test_token_signed_with_another_secret_is_rejected():
    assert read_token(make_token(secret="not-the-real-secret-but-just-as-long-0123")) is None


def test_header_must_start_with_bearer():
    assert optional_user(f"Bearer {make_token()}")["email"] == "test@example.com"
    assert optional_user(make_token()) is None       # missing "Bearer "
    assert optional_user(None) is None               # logged out


def test_parse_origins():
    text = " https://fin-sight-one-wheat.vercel.app/ , http://localhost:3000,, "
    assert parse_origins(text) == ["https://fin-sight-one-wheat.vercel.app", "http://localhost:3000"]
