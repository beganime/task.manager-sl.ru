from fastapi import APIRouter, Depends, Response
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import get_current_user
from app.models import PushToken, User, utcnow
from app.schemas import PushTokenCreate, PushTokenOut

router = APIRouter(prefix="/devices", tags=["devices"])


@router.post("/push-token", response_model=PushTokenOut)
async def register_push_token(
    payload: PushTokenCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> PushToken:
    token = await session.scalar(select(PushToken).where(PushToken.token == payload.token))
    if token is None:
        token = PushToken(
            user_id=user.id,
            token=payload.token,
            platform=payload.platform,
            device_name=payload.device_name,
        )
        session.add(token)
    else:
        token.user_id = user.id
        token.platform = payload.platform
        token.device_name = payload.device_name
        token.last_seen_at = utcnow()
    await session.commit()
    await session.refresh(token)
    return token


@router.delete("/push-token", status_code=204)
async def unregister_push_token(
    payload: PushTokenCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> Response:
    await session.execute(
        delete(PushToken).where(PushToken.user_id == user.id, PushToken.token == payload.token)
    )
    await session.commit()
    return Response(status_code=204)
