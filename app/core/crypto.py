"""Symmetric encryption for PII columns and stored files (Fernet / AES-128-CBC + HMAC)."""

import json
from functools import lru_cache
from typing import Any

from cryptography.fernet import Fernet
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.core.config import get_settings


@lru_cache
def get_fernet() -> Fernet:
    return Fernet(get_settings().FIELD_ENCRYPTION_KEY.encode())


def encrypt_bytes(data: bytes) -> bytes:
    return get_fernet().encrypt(data)


def decrypt_bytes(token: bytes) -> bytes:
    return get_fernet().decrypt(token)


class EncryptedJSON(TypeDecorator[Any]):
    """JSON-serialisable value stored encrypted (for PII-heavy documents such as resume extractions)."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect) -> str | None:  # noqa: ANN001
        if value is None:
            return None
        return encrypt_bytes(json.dumps(value, default=str).encode("utf-8")).decode("ascii")

    def process_result_value(self, value: str | None, dialect) -> Any:  # noqa: ANN001
        if value is None:
            return None
        return json.loads(decrypt_bytes(value.encode("ascii")))


class EncryptedString(TypeDecorator[str]):
    """A text column that is transparently encrypted at rest."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: str | None, dialect) -> str | None:  # noqa: ANN001
        if value is None:
            return None
        return encrypt_bytes(value.encode("utf-8")).decode("ascii")

    def process_result_value(self, value: str | None, dialect) -> str | None:  # noqa: ANN001
        if value is None:
            return None
        return decrypt_bytes(value.encode("ascii")).decode("utf-8")
