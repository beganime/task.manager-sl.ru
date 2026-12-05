from pathlib import Path

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import credentials_error, get_current_user
from app.enums import CORPORATE_ROLES
from app.models import ProjectMember, User
from app.schemas import MeOut, UserOut
from app.security import decode_token
from app.services.access import is_company_manager, is_platform_admin
from app.services.serializers import me_out, user_out
from app.services.uploads import ALLOWED_TYPES, resolve_storage_path, store_upload

router = APIRouter(prefix="/users", tags=["users"])

# Аватарки — только изображения.
AVATAR_TYPES = {".png", ".jpg", ".jpeg", ".webp"}


def visible_users_statement(viewer: User):
    """Кого пользователь может видеть в справочнике.

    * leader/admin — все активные сотрудники компании (личные аккаунты скрыты);
    * manager — коллеги по общим проектам;
    * personal — участники своих личных проектов.
    Email раскрывается только leader/admin (см. `user_out`).
    Сотрудники других компаний (organizations) не видны никому,
    кроме платформенного суперадмина.
    """
    statement = select(User).where(User.is_active.is_(True))
    if not is_platform_admin(viewer) and viewer.organization_id is not None:
        statement = statement.where(
            User.organization_id == viewer.organization_id
        )
    if is_company_manager(viewer):
        return statement.where(User.role.in_(CORPORATE_ROLES))
    my_projects = select(ProjectMember.project_id).where(ProjectMember.user_id == viewer.id)
    colleagues = select(ProjectMember.user_id).where(ProjectMember.project_id.in_(my_projects))
    return statement.where(User.id.in_(colleagues) | (User.id == viewer.id))


@router.get("", response_model=list[UserOut])
async def list_users(
    viewer: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[UserOut]:
    users = list(await session.scalars(visible_users_statement(viewer).order_by(User.full_name)))
    return [user_out(user, viewer) for user in users]


@router.post("/me/avatar", response_model=MeOut)
async def upload_avatar(
    file: UploadFile,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> MeOut:
    suffix = Path((file.filename or "").lower()).suffix
    if suffix not in AVATAR_TYPES:
        allowed = ", ".join(sorted(AVATAR_TYPES))
        raise HTTPException(
            status_code=415, detail=f"Аватарка должна быть изображением: {allowed}"
        )
    _, storage_name, _, _ = await store_upload(file)
    user.avatar_storage_name = storage_name
    await session.commit()
    await session.refresh(user)
    return me_out(user)


@router.get("/{user_id}/avatar")
async def get_avatar(
    user_id: int,
    # <Image> в приложении не умеет слать Bearer-заголовок на всех платформах,
    # поэтому разрешаем токен в query — только для этого безобидного ресурса.
    token: str | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> FileResponse:
    if token is None:
        raise credentials_error()
    try:
        payload = decode_token(token, expected_type="access")
    except (jwt.InvalidTokenError, ValueError, KeyError):
        raise credentials_error() from None
    requester = await session.get(User, payload.user_id)
    if not requester or not requester.is_active or requester.token_version != payload.token_version:
        raise credentials_error()
    user = await session.get(User, user_id)
    if user is None or user.avatar_storage_name is None or (user.organization_id != requester.organization_id and not is_platform_admin(requester)):
        raise HTTPException(status_code=404, detail="Аватарка не найдена")
    path = resolve_storage_path(user.avatar_storage_name)
    content_type = ALLOWED_TYPES.get(path.suffix.lower(), "application/octet-stream")
    # Клиент кэширует аватарку; после смены URL дополняется меткой версии.
    return FileResponse(path, media_type=content_type, headers={"Cache-Control": "private, max-age=3600"})
