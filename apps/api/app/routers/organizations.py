"""Компании платформы: изоляция данных и тема оформления (HEX)."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import get_current_user
from app.models import Organization, User
from app.schemas import OrganizationCreate, OrganizationOut, OrganizationUpdate
from app.services.access import is_platform_admin

router = APIRouter(prefix="/organizations", tags=["organizations"])


def require_superadmin(user: User) -> None:
    if not is_platform_admin(user):
        raise HTTPException(status_code=403, detail="Управлять компаниями может только владелец платформы")


@router.get("", response_model=list[OrganizationOut])
async def list_organizations(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[Organization]:
    """Суперадмин видит все компании; остальные — только свою."""
    require_superadmin(user)
    return list(await session.scalars(select(Organization).order_by(Organization.name)))


@router.post("", response_model=OrganizationOut, status_code=201)
async def create_organization(
    payload: OrganizationCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Organization:
    require_superadmin(user)
    exists = await session.scalar(
        select(func.count(Organization.id)).where(Organization.name == payload.name.strip())
    )
    if exists:
        raise HTTPException(status_code=409, detail="Компания с таким названием уже есть")
    organization = Organization(
        name=payload.name.strip(),
        primary_color=payload.primary_color,
        background_color=payload.background_color,
        surface_color=payload.surface_color,
        text_color=payload.text_color,
    )
    session.add(organization)
    await session.commit()
    await session.refresh(organization)
    return organization


@router.patch("/{organization_id}", response_model=OrganizationOut)
async def update_organization(
    organization_id: int,
    payload: OrganizationUpdate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Organization:
    """Тему и название меняет суперадмин; руководитель компании — только цвета своей."""
    organization = await session.get(Organization, organization_id)
    if organization is None:
        raise HTTPException(status_code=404, detail="Компания не найдена")
    own_theme_only = (
        user.role.value in ("leader", "admin")
        and user.organization_id == organization.id
    )
    if not is_platform_admin(user) and not own_theme_only:
        raise HTTPException(status_code=403, detail="Нет доступа к настройкам компании")
    data = payload.model_dump(exclude_unset=True)
    if data.get("name") and not is_platform_admin(user):
        raise HTTPException(status_code=403, detail="Название компании меняет владелец платформы")
    for field, value in data.items():
        setattr(organization, field, value)
    await session.commit()
    await session.refresh(organization)
    return organization
