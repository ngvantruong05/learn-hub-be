import logging
import time
from functools import lru_cache
from typing import Protocol
from urllib.parse import quote

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError

logger = logging.getLogger(__name__)

STORAGE_ERRORS = (BotoCoreError, ClientError)


class FileStorage(Protocol):
    async def upload(self, key: str, data: bytes) -> None: ...

    async def delete(self, key: str) -> None: ...

    def signed_url(self, key: str, expires_at: int, filename: str) -> str: ...

    async def download(self, key: str) -> bytes: ...


class S3Storage:
    """Private bucket on an S3 compatible service, Backblaze B2 for LearnHub."""

    def __init__(self, endpoint_url: str, region: str, key_id: str, secret: str, bucket: str):
        self.bucket = bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=endpoint_url or None,
            region_name=region or None,
            aws_access_key_id=key_id or None,
            aws_secret_access_key=secret or None,
            config=Config(
                signature_version="s3v4",
                connect_timeout=10,
                read_timeout=60,
                retries={"max_attempts": 3, "mode": "standard"},
                # Not every S3 compatible service accepts the checksums newer SDKs add
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            ),
        )

    async def upload(self, key: str, data: bytes) -> None:
        try:
            await run_in_threadpool(
                self.client.put_object,
                Bucket=self.bucket,
                Key=key,
                Body=data,
                # Download links save the file instead of opening it in the browser
                ContentDisposition="attachment",
            )
        except STORAGE_ERRORS as e:
            logger.warning("Storage upload failed: %s", e)
            raise ServiceUnavailableError("Chưa lưu được tệp, vui lòng thử lại sau.") from e

    async def delete(self, key: str) -> None:
        try:
            await run_in_threadpool(self._delete_all_versions, key)
        except STORAGE_ERRORS as e:
            logger.warning("Storage delete failed for %s: %s", key, e)
            raise ServiceUnavailableError("Chưa xóa được tệp, vui lòng thử lại sau.") from e

    def signed_url(self, key: str, expires_at: int, filename: str) -> str:
        # Saved under the material's name instead of the random storage key
        disposition = f"attachment; filename*=UTF-8''{quote(filename, safe='')}"
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key, "ResponseContentDisposition": disposition},
            ExpiresIn=max(1, expires_at - int(time.time())),
        )

    async def download(self, key: str) -> bytes:
        try:
            return await run_in_threadpool(self._read, key)
        except STORAGE_ERRORS as e:
            logger.warning("Storage download failed for %s: %s", key, e)
            raise ServiceUnavailableError("Chưa đọc được tệp, vui lòng thử lại sau.") from e

    def _read(self, key: str) -> bytes:
        return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def _delete_all_versions(self, key: str) -> None:
        # B2 keeps old versions: a plain delete only hides the file, which still uses space
        listing = self.client.list_object_versions(Bucket=self.bucket, Prefix=key)
        for version in listing.get("Versions", []) + listing.get("DeleteMarkers", []):
            if version["Key"] == key:
                self.client.delete_object(
                    Bucket=self.bucket, Key=key, VersionId=version["VersionId"]
                )


@lru_cache
def get_file_storage() -> FileStorage:
    settings = get_settings()
    return S3Storage(
        settings.s3_endpoint_url,
        settings.s3_region,
        settings.s3_access_key_id,
        settings.s3_secret_access_key,
        settings.s3_bucket,
    )
