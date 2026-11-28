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


class S3EncryptedStorage:
    """Amazon S3 (or any S3-compatible store). Objects are encrypted client-side before upload."""

    def __init__(self, bucket: str, prefix: str = "", *, region: str | None = None, endpoint_url: str | None = None,
                 client: object | None = None) -> None:
        if client is None:
            import boto3

            client = boto3.client("s3", region_name=region, endpoint_url=endpoint_url)
        self.client = client
        self.bucket = bucket
        self.prefix = prefix

    def _key(self, key: str) -> str:
        if ".." in key.split("/") or key.startswith("/"):
            raise ValueError("Invalid storage key")
        return f"{self.prefix}{key}"

    async def save(self, key: str, data: bytes) -> None:
        body = encrypt_bytes(data)
        await asyncio.to_thread(self.client.put_object, Bucket=self.bucket, Key=self._key(key), Body=body,
                                ServerSideEncryption="AES256")

    async def load(self, key: str) -> bytes:
        obj = await asyncio.to_thread(self.client.get_object, Bucket=self.bucket, Key=self._key(key))
        return decrypt_bytes(await asyncio.to_thread(obj["Body"].read))

    async def delete(self, key: str) -> None:
        await asyncio.to_thread(self.client.delete_object, Bucket=self.bucket, Key=self._key(key))


def get_storage() -> StorageBackend:
    s = get_settings()
    if s.STORAGE_BACKEND == "s3":
        if not s.S3_BUCKET:
            raise RuntimeError("STORAGE_BACKEND=s3 needs S3_BUCKET")
        return S3EncryptedStorage(s.S3_BUCKET, s.S3_PREFIX, region=s.S3_REGION, endpoint_url=s.S3_ENDPOINT_URL)
    return LocalEncryptedStorage(s.STORAGE_DIR)
