from fastapi import UploadFile

from app.core.exceptions import PayloadTooLargeError

MB = 1024 * 1024


def upload_body_limit(max_mb: int) -> int:
    """Request size allowed for a file of max_mb, with room for the other form fields."""
    return (max_mb + 1) * MB


async def read_upload(file: UploadFile, max_mb: int) -> bytes:
    max_bytes = max_mb * MB
    data = await file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise PayloadTooLargeError(f"Tệp vượt quá giới hạn {max_mb} MB.")
    return data
