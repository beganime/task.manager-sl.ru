from __future__ import annotations

import argparse
import asyncio
import os
import secrets
import string

from sqlalchemy import func, select

from app.db import SessionLocal, create_schema
from app.enums import NotificationKind, TaskStatus, UserRole
from app.models import Task, User, utcnow
from app.security import hash_password
from app.services.notifications import commit_and_notify, create_notification


def generate_password(length: int = 20) -> str:
    alphabet = string.ascii_letters + string.digits + "-_%+"
    while True:
        value = "".join(secrets.choice(alphabet) for _ in range(length))
        if any(char.islower() for char in value) and any(char.isupper() for char in value) and any(
            char.isdigit() for char in value
        ):
            return value


async def bootstrap_owner(email: str, full_name: str) -> None:
    await create_schema()
    password = os.getenv("BOOTSTRAP_PASSWORD") or generate_password()
    async with SessionLocal() as session:
        existing = await session.scalar(
            select(User).where(func.lower(User.email) == email.lower())
        )
        if existing is not None:
            raise SystemExit(f"Пользователь {email} уже существует")
        user = User(
            email=email.lower(),
            full_name=full_name.strip(),
            password_hash=hash_password(password),
            role=UserRole.LEADER,
            timezone="Europe/Moscow",
        )
        session.add(user)
        await session.commit()
    print(f"OWNER_EMAIL={email.lower()}")
    print(f"TEMPORARY_PASSWORD={password}")
    print("Смените пароль сразу после первого входа.")


async def notify_overdue() -> None:
    async with SessionLocal() as session:
        tasks = list(
            await session.scalars(
                select(Task).where(
                    Task.due_at < utcnow(),
                    Task.status.notin_((TaskStatus.DONE, TaskStatus.CANCELLED)),
                    Task.overdue_prompted_at.is_(None),
                )
            )
        )
        for task in tasks:
            task.overdue_prompted_at = utcnow()
            await create_notification(
                session,
                task.primary_assignee_id,
                NotificationKind.OVERDUE,
                "Задача просрочена",
                f"«{task.title}»: укажите причину задержки и обновите статус.",
                task.id,
            )
        await commit_and_notify(session)
    print(f"OVERDUE_NOTIFICATIONS={len(tasks)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Elite Task production utilities")
    subparsers = parser.add_subparsers(dest="command", required=True)
    owner = subparsers.add_parser("bootstrap-owner")
    owner.add_argument("--email", default="admin@manager-sl.ru")
    owner.add_argument("--full-name", default="Владелец Elite Task")
    subparsers.add_parser("notify-overdue")
    args = parser.parse_args()
    if args.command == "bootstrap-owner":
        asyncio.run(bootstrap_owner(args.email, args.full_name))
    elif args.command == "notify-overdue":
        asyncio.run(notify_overdue())


if __name__ == "__main__":
    main()
