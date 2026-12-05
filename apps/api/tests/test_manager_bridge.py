import asyncio
import uuid
import pytest
from sqlalchemy import select
from app.config import get_settings
from app.manager_models import ManagerIdentity
from app.models import User, Task, Project, Organization
from app.routers import manager_bridge as bridge
from app.services import notifications
from tests import conftest
from tests.conftest import login_headers


@pytest.fixture
def linked(client, monkeypatch):
    monkeypatch.setattr(get_settings(), 'manager_sl_service_token', 'test-bridge-secret')
    async def no_delivery(*args): pass
    monkeypatch.setattr(notifications, 'dispatch_pending_notifications', no_delivery)
    async def setup():
        async with conftest.session_factory() as session:
            users = list(await session.scalars(select(User).order_by(User.id)))
            for u in users:
                if u.organization_id == 1:
                    session.add(ManagerIdentity(manager_id=u.id, task_user_id=u.id))
            await session.commit()
            return {u.email: u.id for u in users}
    ids = asyncio.run(setup())
    return {'Authorization': 'Bearer test-bridge-secret'}, ids


def payload(ids):
    return dict(request_id=str(uuid.uuid4()), actor_id=ids['leader@elite-task.ru'],
        assignee_id=ids['olesya@elite-task.ru'], title='Проверить договор', description='Изолированный тест')


def test_personal_retry_and_visibility(client, linked):
    headers, ids = linked
    data = payload(ids)
    result = client.post('/integrations/manager/tasks', json=data, headers=headers)
    assert result.status_code == 200, result.text
    tid = result.json()['task_id']
    assert client.post('/integrations/manager/tasks', json=data, headers=headers).json()['task_id'] == tid
    data['title'] = 'Изменённая задача'
    assert client.post('/integrations/manager/tasks', json=data, headers=headers).status_code == 409
    assert client.get(f'/tasks/{tid}', headers=login_headers(client, 'olesya@elite-task.ru')).status_code == 200
    assert client.get(f'/tasks/{tid}', headers=login_headers(client, 'maya@elite-task.ru')).status_code == 404
    own = client.post('/integrations/manager/current', json={'actor_id':ids['olesya@elite-task.ru']}, headers=headers)
    assert tid in [t['id'] for t in own.json()['tasks']]
    other = client.post('/integrations/manager/current', json={'actor_id':ids['maya@elite-task.ru']}, headers=headers)
    assert tid not in [t['id'] for t in other.json()['tasks']]
    assert client.post('/integrations/manager/tasks', json=payload(ids)).status_code == 401


def test_project_scope(client, linked):
    headers, ids = linked
    projects = client.post('/integrations/manager/projects', json={'actor_id': ids['leader@elite-task.ru']}, headers=headers)
    assert projects.status_code == 200, projects.text
    data = payload(ids)
    data['project_id'] = projects.json()['projects'][0]['id']
    result = client.post('/integrations/manager/tasks', json=data, headers=headers)
    assert result.status_code == 200, result.text
    data = payload(ids)
    data['assignee_id'] = 99999
    assert client.post('/integrations/manager/tasks', json=data, headers=headers).status_code == 403


def test_sso_binding_and_tokens(client, linked, monkeypatch):
    headers, ids = linked
    # HTTPS is required by the host-only secure state cookie.
    start = client.get('https://testserver/integrations/manager/start', follow_redirects=False)
    assert start.status_code == 303
    state = start.cookies.get(bridge.COOKIE)
    monkeypatch.setattr(bridge, 'consume', lambda code, state: {'manager_id': ids['olesya@elite-task.ru'], 'email': 'olesya@elite-task.ru'})
    form = {'code': 'a' * 43, 'state': state}
    url = 'https://testserver/integrations/manager/callback'
    assert client.post(url, data=form, headers={'Origin': 'https://evil.example'}).status_code == 403
    assert client.post(url, data={**form, 'state': 'b'*43}, headers={'Origin': 'https://manager-sl.ru'}).status_code == 403
    result = client.post(url, data=form, headers={'Origin': 'https://manager-sl.ru'})
    assert result.status_code == 200, result.text
    assert 'elite-task-token' in result.text
    assert result.headers['Cache-Control'] == 'no-store'
    assert client.post(url, data=form, headers={'Origin': 'https://manager-sl.ru'}).status_code == 403
