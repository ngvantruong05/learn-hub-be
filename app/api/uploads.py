from fastapi import UploadFile

from app.core.exceptions import PayloadTooLargeError


async def read_upload(file: UploadFile, max_mb: int) -> bytes:
    max_bytes = max_mb * 1024 * 1024
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise PayloadTooLargeError(f"Tệp vượt quá giới hạn {max_mb} MB.")
    return data
