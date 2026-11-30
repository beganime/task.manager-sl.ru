from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.dependencies import get_current_user
from app.models import TaskFolder, TaskFolderItem, User
from app.services.access import ensure_task_access

router = APIRouter(prefix="/tasks", tags=["task-folders"])


class FolderInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Укажите название папки")
        return value


class FolderOut(BaseModel):
    id: int
    name: str


class FolderMove(BaseModel):
    folder_id: int | None = Field(default=None, gt=0)


async def own_folder(folder_id: int, user: User, session: AsyncSession) -> TaskFolder:
    folder = await session.scalar(
        select(TaskFolder)
        .where(TaskFolder.id == folder_id, TaskFolder.user_id == user.id)
        .with_for_update()
    )
    if folder is None:
        raise HTTPException(404, "Папка не найдена")
    return folder


@router.get("/folders", response_model=list[FolderOut])
async def list_folders(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    folders = await session.scalars(
        select(TaskFolder).where(TaskFolder.user_id == user.id).order_by(TaskFolder.id)
    )
    return [FolderOut(id=f.id, name=f.name) for f in folders]


@router.post("/folders", response_model=FolderOut, status_code=201)
async def create_folder(
    payload: FolderInput,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    folder = TaskFolder(user_id=user.id, name=payload.name)
    session.add(folder)
    await session.commit()
    return FolderOut(id=folder.id, name=folder.name)


@router.patch("/folders/{folder_id}", response_model=FolderOut)
async def rename_folder(
    folder_id: int,
    payload: FolderInput,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    folder = await own_folder(folder_id, user, session)
    folder.name = payload.name
    await session.commit()
    return FolderOut(id=folder.id, name=folder.name)


@router.delete("/folders/{folder_id}", status_code=204)
async def delete_folder(
    folder_id: int,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    folder = await own_folder(folder_id, user, session)
    await session.execute(delete(TaskFolderItem).where(TaskFolderItem.folder_id == folder.id))
    await session.delete(folder)
    await session.commit()
    return Response(status_code=204)


@router.patch("/{task_id}/folder", status_code=204)
async def move_task(
    task_id: int,
    payload: FolderMove,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    await ensure_task_access(session, user, task_id)
    if payload.folder_id is not None:
        await own_folder(payload.folder_id, user, session)
    # Serialize moves of the same task/user, including the initially unfiled case.
    await session.scalar(select(User).where(User.id == user.id).with_for_update())
    item = await session.get(TaskFolderItem, (user.id, task_id))
    if payload.folder_id is None:
        if item:
            await session.delete(item)
    elif item:
        item.folder_id = payload.folder_id
    else:
        session.add(TaskFolderItem(user_id=user.id, task_id=task_id, folder_id=payload.folder_id))
    await session.commit()
    return Response(status_code=204)
