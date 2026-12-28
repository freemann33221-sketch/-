import base64
import hashlib
import hmac
import json
import secrets
import time
from binascii import Error as Base64Error

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import CustomerAccount

TOKEN_LIFETIME_SECONDS = 12 * 60 * 60
_DUMMY_PASSWORD_HASH = None


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=2**14,
        r=8,
        p=1,
        dklen=32,
    )
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, encoded_hash: str) -> bool:
    try:
        algorithm, salt_hex, digest_hex = encoded_hash.split("$")
        if algorithm != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected_digest = bytes.fromhex(digest_hex)
    except ValueError:
        return False
    actual_digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=2**14,
        r=8,
        p=1,
        dklen=len(expected_digest),
    )
    return hmac.compare_digest(actual_digest, expected_digest)


def create_access_token(account_id: int) -> str:
    payload = json.dumps(
        {"sub": account_id, "exp": int(time.time()) + TOKEN_LIFETIME_SECONDS},
        separators=(",", ":"),
    ).encode("utf-8")
    encoded_payload = base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii")
    signature = hmac.new(
        settings.auth_token_secret.encode("utf-8"),
        encoded_payload.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    return f"{encoded_payload}.{signature}"


def _account_id_from_token(token: str) -> int:
    try:
        encoded_payload, signature = token.split(".")
        expected_signature = hmac.new(
            settings.auth_token_secret.encode("utf-8"),
            encoded_payload.encode("ascii"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(signature, expected_signature):
            raise ValueError("Invalid token signature.")
        payload_bytes = base64.urlsafe_b64decode(
            encoded_payload + "=" * (-len(encoded_payload) % 4)
        )
        payload = json.loads(payload_bytes)
        account_id = payload["sub"]
        if type(account_id) is not int or payload["exp"] <= int(time.time()):
            raise ValueError("Expired or invalid token.")
        return account_id
    except (ValueError, KeyError, TypeError, UnicodeDecodeError, Base64Error) as error:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Your session is invalid or has expired. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from error


def _get_account(
    authorization: str | None,
    db: Session,
    *,
    required: bool,
) -> CustomerAccount | None:
    if not authorization:
        if required:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Please sign in to view your account.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return None
    scheme, separator, token = authorization.partition(" ")
    if not separator or scheme.lower() != "bearer" or not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid bearer token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    account = db.get(CustomerAccount, _account_id_from_token(token))
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Your account is no longer available.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return account


def optional_customer_account(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> CustomerAccount | None:
    return _get_account(authorization, db, required=False)


def current_customer_account(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> CustomerAccount:
    account = _get_account(authorization, db, required=True)
    assert account is not None
    return account


def verify_login_password(password: str, encoded_hash: str | None) -> bool:
    global _DUMMY_PASSWORD_HASH
    if encoded_hash is None:
        if _DUMMY_PASSWORD_HASH is None:
            _DUMMY_PASSWORD_HASH = hash_password("not-a-customer-password")
        verify_password(password, _DUMMY_PASSWORD_HASH)
        return False
    return verify_password(password, encoded_hash)
