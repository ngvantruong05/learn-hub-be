import logging

import firebase_admin
from firebase_admin import auth
from starlette.concurrency import run_in_threadpool

from app.core.config import get_settings
from app.core.exceptions import UnauthorizedError
from app.schemas.user import AuthUser

logger = logging.getLogger(__name__)


def init_firebase() -> None:
    try:
        firebase_admin.get_app()
    except ValueError:
        settings = get_settings()
        if not settings.firebase_project_id:
            logger.warning("FIREBASE_PROJECT_ID is not set, authenticated requests will fail")
        # Verifying ID tokens only needs the project id, no service account required
        firebase_admin.initialize_app(options={"projectId": settings.firebase_project_id})


async def verify_token(token: str) -> AuthUser:
    try:
        decoded = await run_in_threadpool(auth.verify_id_token, token)
    except auth.ExpiredIdTokenError as e:
        raise UnauthorizedError("Token has expired") from e
    except (auth.InvalidIdTokenError, ValueError) as e:
        raise UnauthorizedError("Invalid token") from e

    return AuthUser(
        uid=decoded["uid"],
        email=decoded.get("email"),
        name=decoded.get("name"),
        picture=decoded.get("picture"),
    )
