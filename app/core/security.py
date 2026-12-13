import logging

import firebase_admin
from firebase_admin import auth, credentials
from google.auth.credentials import AnonymousCredentials
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.exceptions import ServiceUnavailableError, UnauthorizedError
from app.schemas.user import AuthUser

logger = logging.getLogger(__name__)


class _VerifyOnlyCredential(credentials.Base):
    """Verifying ID tokens only needs Google's public keys, not a service account."""

    def get_credential(self):
        return AnonymousCredentials()


def init_firebase() -> None:
    try:
        firebase_admin.get_app()
    except ValueError:
        settings = get_settings()
        if not settings.firebase_project_id:
            logger.warning("FIREBASE_PROJECT_ID is not set, authenticated requests will fail")
        firebase_admin.initialize_app(
            _VerifyOnlyCredential(), options={"projectId": settings.firebase_project_id}
        )


async def verify_token(token: str) -> AuthUser:
    try:
        decoded = await run_in_threadpool(auth.verify_id_token, token)
    except auth.ExpiredIdTokenError as e:
        raise UnauthorizedError("Phiên đăng nhập đã hết hạn, vui lòng đăng nhập lại.") from e
    except auth.CertificateFetchError as e:
        raise ServiceUnavailableError(
            "Chưa xác minh được phiên đăng nhập, vui lòng thử lại sau."
        ) from e
    except (auth.InvalidIdTokenError, ValueError) as e:
        raise UnauthorizedError("Phiên đăng nhập không hợp lệ, vui lòng đăng nhập lại.") from e

    return AuthUser(
        uid=decoded["uid"],
        email=decoded.get("email"),
        name=decoded.get("name"),
        picture=decoded.get("picture"),
    )
