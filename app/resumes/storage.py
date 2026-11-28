"""File storage behind an interface so a local disk can later be swapped for S3."""

import asyncio
from pathlib import Path
from typing import Protocol

from app.core.config import get_settings
from app.core.crypto import decrypt_bytes, encrypt_bytes


class StorageBackend(Protocol):
    async def save(self, key: str, data: bytes) -> None: ...
    async def load(self, key: str) -> bytes: ...
    async def delete(self, key: str) -> None: ...


class LocalEncryptedStorage:
    """Stores files encrypted with the app key. load() returns the exact original bytes."""

    def __init__(self, base_dir: str | Path) -> None:
        self.base = Path(base_dir).resolve()

    def _path(self, key: str) -> Path:
        path = (self.base / key).resolve()
        if not path.is_relative_to(self.base):
            raise ValueError("Invalid storage key")
        return path

    async def save(self, key: str, data: bytes) -> None:
        path = self._path(key)

        def _write() -> None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(encrypt_bytes(data))

        await asyncio.to_thread(_write)

    async def load(self, key: str) -> bytes:
        path = self._path(key)
        return decrypt_bytes(await asyncio.to_thread(path.read_bytes))

    async def delete(self, key: str) -> None:
        path = self._path(key)
        await asyncio.to_thread(path.unlink, True)


def get_storage() -> StorageBackend:
    return LocalEncryptedStorage(get_settings().STORAGE_DIR)
