from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

passwords = PasswordHash((Argon2Hasher(),))
ALGORITHM = "HS256"


def create_access_token(user_id: int, key: str, expires_minutes: int) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=expires_minutes)},
        key,
        algorithm=ALGORITHM,
    )


def read_user_id(token: str, key: str) -> int:
    claims = jwt.decode(token, key, algorithms=[ALGORITHM], options={"require": ["sub", "exp"]})
    subject = claims["sub"]
    if not isinstance(subject, str) or not subject.isascii() or not subject.isdecimal():
        raise jwt.InvalidTokenError("Invalid user ID")
    return int(subject)
