from collections.abc import Callable, Coroutine
from typing import Any

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.enums import UserRole
from app.models import User, utcnow
from app.security import decode_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def credentials_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Недействительная или просроченная сессия",
        headers={"WWW-Authenticate": "Bearer"},
    )


# Метку «был в сети» обновляем не чаще раза в минуту — иначе каждый запрос
# превращался бы в лишний UPDATE.
LAST_SEEN_THROTTLE_SECONDS = 60


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    session: AsyncSession = Depends(get_session),
) -> User:
    try:
        payload = decode_token(token, expected_type="access")
    except (jwt.InvalidTokenError, ValueError, KeyError):
        raise credentials_error() from None
    user = await session.get(User, payload.user_id)
    # token_version: после «выйти со всех устройств» или смены пароля старые токены отзываются.
    if not user or not user.is_active or user.token_version != payload.token_version:
        raise credentials_error()
    now = utcnow()
    if (
        user.last_seen_at is None
        or (now - user.last_seen_at).total_seconds() > LAST_SEEN_THROTTLE_SECONDS
    ):
        user.last_seen_at = now
        await session.commit()
    return user


def require_roles(*roles: UserRole) -> Callable[..., Coroutine[Any, Any, User]]:
    async def dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles and not (UserRole.SUPERADMIN in roles and user.is_superadmin):
            raise HTTPException(status_code=403, detail="Недостаточно прав")
        return user

    return dependency
