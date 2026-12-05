"""Company-scoped handoff and browser-bound, one-use ManagerSL login."""
import asyncio
import hashlib
import hmac
import json
import re
import secrets
from datetime import datetime
from urllib.parse import urlencode, urlsplit
from urllib.request import Request as URLRequest, urlopen
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, or_
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import get_settings
from app.db import get_session
from app.enums import NotificationKind, TaskPriority, TaskStatus
from app.manager_models import ManagerIdentity, ManagerPersonalProject, ManagerTaskReceipt
from app.models import ActivityLog, Project, ProjectMember, Task, TaskCollaborator, TaskHidden, User
from app.security import create_access_token, create_refresh_token
from app.services.access import accessible_projects_clause, ensure_assignment_allowed, ensure_project_access, ensure_project_tree_writable, ensure_task_access, is_company_manager, task_visibility_clause
from app.services.notifications import commit_and_notify, create_notification

router = APIRouter(prefix='/integrations/manager', tags=['manager'])
COOKIE = '__Host-manager-sso'


def trusted(request: Request):
    secret = get_settings().manager_sl_service_token
    if not secret or not hmac.compare_digest(request.headers.get('authorization', ''), 'Bearer ' + secret):
        raise HTTPException(401, 'Unauthorized')


async def identity(session, manager_id):
    link = await session.get(ManagerIdentity, manager_id)
    user = await session.get(User, link.task_user_id) if link else None
    if not user or not user.is_active or user.organization_id != 1:
        raise HTTPException(403, 'Аккаунт не связан с активным сотрудником Students Life')
    return user


class Actor(BaseModel):
    model_config = ConfigDict(extra='forbid')
    actor_id: int = Field(gt=0)


class Handoff(Actor):
    request_id: UUID
    assignee_id: int = Field(gt=0)
    project_id: int | None = Field(default=None, gt=0)
    title: str = Field(min_length=2, max_length=240)
    description: str = Field(default='', max_length=20000)
    priority: TaskPriority = TaskPriority.MEDIUM
    due_at: datetime | None = None

    @field_validator('due_at')
    @classmethod
    def aware_deadline(cls, value):
        if value and value.tzinfo is None:
            raise ValueError('Укажите часовой пояс срока')
        return value


@router.post('/projects', dependencies=[Depends(trusted)])
async def projects(payload: Actor, session: AsyncSession = Depends(get_session)):
    actor = await identity(session, payload.actor_id)
    rows = await session.scalars(select(Project).where(Project.organization_id == 1,
        Project.is_personal.is_(False), Project.is_archived.is_(False), accessible_projects_clause(actor)).order_by(Project.name))
    return {'projects': [{'id': p.id, 'name': p.name} for p in rows]}


@router.post('/tasks', dependencies=[Depends(trusted)])
async def handoff(payload: Handoff, session: AsyncSession = Depends(get_session)):
    actor = await identity(session, payload.actor_id)
    assignee = await identity(session, payload.assignee_id)
    # Serialize retries and personal-project creation for this actor on PostgreSQL.
    await session.scalar(select(User).where(User.id == actor.id).with_for_update())
    digest = hashlib.sha256(payload.model_dump_json().encode()).hexdigest()
    receipt = await session.get(ManagerTaskReceipt, str(payload.request_id))
    if receipt:
        if receipt.payload_hash != digest:
            raise HTTPException(409, 'Этот номер отправки уже использован для другой задачи')
        return {'task_id': receipt.task_id}
    if payload.project_id:
        if not is_company_manager(actor):
            raise HTTPException(403, 'Для постановки в проект нужны права руководства в Elite Task')
        project = await ensure_project_access(session, actor, payload.project_id)
        if project.organization_id != 1 or project.is_personal:
            raise HTTPException(403, 'Выберите корпоративный проект Students Life')
        await ensure_project_access(session, assignee, project.id)
        await ensure_assignment_allowed(session, actor, project, assignee.id)
    else:
        pair = await session.scalar(select(ManagerPersonalProject).where(
            ManagerPersonalProject.actor_id == actor.id, ManagerPersonalProject.assignee_id == assignee.id))
        if pair:
            project = await ensure_project_access(session, actor, pair.project_id)
            await ensure_project_access(session, assignee, pair.project_id)
        else:
            project = Project(name='Поручения из ManagerSL', owner_id=assignee.id,
                organization_id=1, is_personal=True)
            session.add(project)
            await session.flush()
            session.add_all([ProjectMember(project_id=project.id, user_id=uid) for uid in {actor.id, assignee.id}])
            session.add(ManagerPersonalProject(actor_id=actor.id, assignee_id=assignee.id, project_id=project.id))
    await ensure_project_tree_writable(session, project)
    task = Task(project_id=project.id, creator_id=actor.id, primary_assignee_id=assignee.id,
        title=payload.title, description=payload.description, status=TaskStatus.NEW,
        priority=payload.priority, due_at=payload.due_at)
    session.add(task)
    await session.flush()
    session.add(ManagerTaskReceipt(request_id=str(payload.request_id), payload_hash=digest, task_id=task.id))
    session.add(ActivityLog(task_id=task.id, actor_id=actor.id, action='task.created',
        details={'source': 'ManagerSL', 'assignee_id': assignee.id, 'request_id': str(payload.request_id)}))
    if actor.id != assignee.id:
        await create_notification(session, assignee.id, NotificationKind.ASSIGNED, 'Назначена новая задача', task.title, task.id)
    await commit_and_notify(session)
    return {'task_id': task.id}


@router.post('/current', dependencies=[Depends(trusted)])
async def current(payload: Actor, session: AsyncSession = Depends(get_session)):
    user = await identity(session, payload.actor_id)
    rows = await session.execute(select(Task, Project.name).join(Project, Project.id == Task.project_id).where(
        Project.organization_id == 1, Project.is_archived.is_(False), Task.deleted_at.is_(None),
        Task.status.notin_([TaskStatus.DONE, TaskStatus.CANCELLED]), task_visibility_clause(user),
        Task.id.notin_(select(TaskHidden.task_id).where(TaskHidden.user_id == user.id)),
        or_(Task.primary_assignee_id == user.id, Task.creator_id == user.id,
            Task.id.in_(select(TaskCollaborator.task_id).where(TaskCollaborator.user_id == user.id))))
        .order_by(Task.created_at.desc()).limit(200))
    labels = {'new':'Новая', 'in_progress':'В работе', 'waiting':'Ожидание', 'review':'На проверке'}
    return {'tasks':[{'id':t.id,'title':t.title,'project':name,'status':labels.get(t.status,t.status),
        'due_at':t.due_at.isoformat() if t.due_at else None} for t,name in rows]}


@router.get('/start')
async def start(task: int | None = None):
    if task is not None and not 0 < task < 10**18:
        raise HTTPException(400, 'Некорректная задача')
    state = secrets.token_urlsafe(32)
    query = {'state': state}
    if task: query['task'] = str(task)
    response = RedirectResponse(get_settings().manager_sl_api_url.rstrip('/') + '/portal/elite/authorize/?' + urlencode(query), status_code=303)
    response.set_cookie(COOKIE, state, max_age=120, secure=True, httponly=True, samesite='lax', path='/')
    response.headers['Cache-Control'] = 'no-store'
    return response


def consume(code, state):
    settings = get_settings()
    request = URLRequest(settings.manager_sl_api_url.rstrip('/') + '/portal/elite/consume/',
        data=json.dumps({'code': code, 'state': state}).encode(),
        headers={'Authorization': 'Bearer ' + settings.manager_sl_service_token, 'Content-Type': 'application/json'}, method='POST')
    with urlopen(request, timeout=10) as response:
        return json.load(response)


@router.post('/callback')
async def callback(request: Request, session: AsyncSession = Depends(get_session)):
    parts = urlsplit(get_settings().manager_sl_api_url)
    if request.headers.get('origin') != f'{parts.scheme}://{parts.netloc}':
        raise HTTPException(403, 'Недопустимый источник входа')
    form = await request.form()
    code, state = str(form.get('code', '')), str(form.get('state', ''))
    if not re.fullmatch(r'[A-Za-z0-9_-]{32,128}', code) or not re.fullmatch(r'[A-Za-z0-9_-]{32,128}', state) or not hmac.compare_digest(state, request.cookies.get(COOKIE, '')):
        raise HTTPException(403, 'Повторите переход из ManagerSL в этой вкладке')
    try:
        source = await asyncio.to_thread(consume, code, state)
    except Exception:
        raise HTTPException(403, 'Ссылка входа истекла. Откройте Elite Task из ManagerSL ещё раз') from None
    user = await identity(session, source['manager_id'])
    if user.email.casefold() != source['email'].casefold():
        raise HTTPException(403, 'Соответствие аккаунтов требует проверки')
    task = source.get('task_id')
    if task:
        await ensure_task_access(session, user, int(task))
    target = '/app.html' + ('?task=' + str(int(task)) if task else '')
    nonce = secrets.token_urlsafe(20)
    script = 'localStorage.setItem("elite-task-token",' + json.dumps(create_access_token(user.id, user.token_version)) + ');localStorage.setItem("elite-task-refresh-token",' + json.dumps(create_refresh_token(user.id, user.token_version)) + ');location.replace(' + json.dumps(target) + ');'
    response = HTMLResponse('<!doctype html><html lang="ru"><meta charset="utf-8"><title>Вход в Elite Task</title><p>Выполняется вход в Elite Task…</p><script nonce="' + nonce + '">' + script + '</script></html>')
    response.delete_cookie(COOKIE, path='/', secure=True, httponly=True, samesite='lax')
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Content-Security-Policy'] = "default-src 'none'; script-src 'nonce-" + nonce + "'; frame-ancestors 'none'; base-uri 'none'"
    return response
