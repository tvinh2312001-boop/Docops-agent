"""S3/MinIO object storage client with async wrappers for non-blocking FastAPI/ARQ usage."""

from __future__ import annotations

import asyncio
from typing import Protocol

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError


class StorageBackend(Protocol):
    """Minimal object storage interface for PDFs."""

    async def ensure_bucket(self) -> None: ...

    async def upload_bytes(
        self,
        key: str,
        data: bytes,
        content_type: str = "application/pdf",
    ) -> str: ...

    async def download_bytes(self, key: str) -> bytes: ...


class S3ObjectStorage:
    """Boto3 S3 client configured for local MinIO or AWS S3."""

    def __init__(
        self,
        *,
        endpoint_url: str,
        access_key: str,
        secret_key: str,
        bucket: str,
        region: str = "us-east-1",
    ) -> None:
        self._bucket = bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=endpoint_url or None,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region,
            config=Config(signature_version="s3v4"),
        )

    def _ensure_bucket_sync(self) -> None:
        try:
            self._client.head_bucket(Bucket=self._bucket)
        except ClientError:
            self._client.create_bucket(Bucket=self._bucket)

    async def ensure_bucket(self) -> None:
        await asyncio.to_thread(self._ensure_bucket_sync)

    def _upload_sync(self, key: str, data: bytes, content_type: str) -> str:
        self._client.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        return f"s3://{self._bucket}/{key}"

    async def upload_bytes(
        self,
        key: str,
        data: bytes,
        content_type: str = "application/pdf",
    ) -> str:
        return await asyncio.to_thread(self._upload_sync, key, data, content_type)

    def _download_sync(self, key: str) -> bytes:
        response = self._client.get_object(Bucket=self._bucket, Key=key)
        body: bytes = response["Body"].read()
        return body

    async def download_bytes(self, key: str) -> bytes:
        return await asyncio.to_thread(self._download_sync, key)
