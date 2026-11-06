import io
import logging
import time
from functools import lru_cache
from typing import Protocol

import cloudinary
import cloudinary.exceptions
import cloudinary.uploader
import cloudinary.utils
import httpx
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError

logger = logging.getLogger(__name__)

# `authenticated` files can only be fetched through a signed link, unlike the default
# `upload` type where anyone holding the URL can read the document
ASSET_OPTIONS = {"resource_type": "raw", "type": "authenticated"}
UPLOAD_TIMEOUT_SECONDS = 60
INTERNAL_LINK_SECONDS = 60


class FileStorage(Protocol):
    async def upload(self, key: str, data: bytes) -> None: ...

    async def delete(self, key: str) -> None: ...

    def signed_url(self, key: str, expires_at: int) -> str: ...

    async def download(self, key: str) -> bytes: ...


class CloudinaryStorage:
    def __init__(self, cloud_name: str, api_key: str, api_secret: str):
        cloudinary.config(
            cloud_name=cloud_name, api_key=api_key, api_secret=api_secret, secure=True
        )

    async def upload(self, key: str, data: bytes) -> None:
        try:
            await run_in_threadpool(
                cloudinary.uploader.upload,
                io.BytesIO(data),
                public_id=key,
                overwrite=False,
                timeout=UPLOAD_TIMEOUT_SECONDS,
                **ASSET_OPTIONS,
            )
        except cloudinary.exceptions.Error as e:
            logger.warning("Cloudinary upload failed: %s", e)
            raise ServiceUnavailableError("Cannot store the file right now") from e

    async def delete(self, key: str) -> None:
        try:
            await run_in_threadpool(
                cloudinary.uploader.destroy, key, invalidate=True, **ASSET_OPTIONS
            )
        except cloudinary.exceptions.Error as e:
            logger.warning("Cloudinary delete failed for %s: %s", key, e)
            raise ServiceUnavailableError("Cannot delete the file right now") from e

    def signed_url(self, key: str, expires_at: int) -> str:
        return cloudinary.utils.private_download_url(
            key, "", expires_at=expires_at, attachment=True, **ASSET_OPTIONS
        )

    async def download(self, key: str) -> bytes:
        url = self.signed_url(key, int(time.time()) + INTERNAL_LINK_SECONDS)
        try:
            async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
                response = await client.get(url)
                response.raise_for_status()
        except httpx.HTTPError as e:
            # The URL holds the signature and API key, so it must stay out of the logs
            logger.warning("Cloudinary download failed: %s", type(e).__name__)
            raise ServiceUnavailableError("Cannot read the file right now") from None
        return response.content


@lru_cache
def get_file_storage() -> FileStorage:
    settings = get_settings()
    return CloudinaryStorage(
        settings.cloudinary_cloud_name,
        settings.cloudinary_api_key,
        settings.cloudinary_api_secret,
    )
