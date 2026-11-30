"""Создаёт демо-компанию, демо-аккаунт и демо-данные для ревью App Store.

Идемпотентен: повторный запуск не дублирует записи.
Пароль задаётся через APP_REVIEW_PASSWORD и не хранится в исходниках.
Запуск на сервере: из каталога apps/api текущего релиза, с env из
/etc/elite-task/elite-task.env.
"""

import asyncio
import os
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.db import SessionLocal
from app.enums import TaskPriority, TaskStatus, UserRole
from app.models import Organization, Project, ProjectMember, ProjectMessage, Task, User
from app.security import hash_password

EMAIL = "appreview@elitetask.app"
PASSWORD = os.environ["APP_REVIEW_PASSWORD"]
ORG_NAME = "Demo Company (App Review)"


async def main() -> None:
    async with SessionLocal() as session:
        org = await session.scalar(select(Organization).where(Organization.name == ORG_NAME))
        if org is None:
            org = Organization(name=ORG_NAME)
            session.add(org)
            await session.flush()

        user = await session.scalar(select(User).where(User.email == EMAIL))
        if user is None:
            user = User(
                email=EMAIL,
                full_name="Apple Reviewer",
                password_hash=hash_password(PASSWORD),
                role=UserRole.MANAGER,
                timezone="Europe/Moscow",
                reminder_enabled=False,
                organization_id=org.id,
            )
            session.add(user)
            await session.flush()
        else:
            user.organization_id = org.id
            user.is_active = True
            # На случай, если пароль меняли — возвращаем ревью-пароль.
            user.password_hash = hash_password(PASSWORD)

        project = await session.scalar(
            select(Project).where(Project.name == "Demo Project", Project.organization_id == org.id)
        )
        if project is None:
            now = datetime.now(UTC)
            project = Project(
                name="Demo Project",
                description="Демонстрационный проект для ревью App Store.",
                owner_id=user.id,
                organization_id=org.id,
            )
            session.add(project)
            await session.flush()
            session.add(ProjectMember(project_id=project.id, user_id=user.id))

            sub = Project(
                name="Client Onboarding",
                description="Подпроект: показывает вложенность проектов.",
                owner_id=user.id,
                organization_id=org.id,
                parent_id=project.id,
            )
            session.add(sub)
            await session.flush()

            demo_tasks = [
                ("Подготовить презентацию для клиента", TaskStatus.IN_PROGRESS, TaskPriority.HIGH, 1),
                ("Ответить на письмо партнёра", TaskStatus.NEW, TaskPriority.CRITICAL, 0),
                ("Проверить отчёт за неделю", TaskStatus.WAITING, TaskPriority.MEDIUM, 3),
                ("Запланировать созвон команды", TaskStatus.NEW, TaskPriority.MEDIUM, 2),
                ("Онбординг нового сотрудника", TaskStatus.DONE, TaskPriority.LOW, -1),
            ]
            for title, status, priority, day_offset in demo_tasks:
                session.add(
                    Task(
                        project_id=project.id,
                        creator_id=user.id,
                        primary_assignee_id=user.id,
                        title=title,
                        description="Демонстрационная задача для ревью App Store.",
                        status=status,
                        priority=priority,
                        due_at=now + timedelta(days=day_offset),
                        completed_at=now - timedelta(days=1) if status == TaskStatus.DONE else None,
                    )
                )

            session.add(
                ProjectMessage(
                    project_id=project.id,
                    author_id=user.id,
                    body="Добро пожаловать в демо-проект! Здесь работает чат команды.",
                )
            )

        await session.commit()
        print(f"OK user_id={user.id} org_id={org.id}")


asyncio.run(main())
