from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.config import get_settings
from app.routers import integrations
from tests.helpers import corporate_project, leader, maya, olesya, user_id


def test_author_only_root_and_independent_collaborator_subtask(client):
    boss, worker, other = leader(client), olesya(client), maya(client)
    project = corporate_project(client, boss)
    payload = dict(project_id=project['id'], title='Проверка доступа', primary_assignee_id=user_id(client, other), collaborator_ids=[user_id(client, worker)])
    root = client.post('/tasks', headers=boss, json=payload).json()
    child = client.post('/tasks', headers=boss, json={**payload, 'parent_task_id': root['id']}).json()
    assert client.patch(f"/tasks/{root['id']}", headers=worker, json={'status':'done'}).status_code == 403
    assert client.patch(f"/tasks/{child['id']}", headers=worker, json={'status':'done'}).status_code == 200
    assert client.patch(f"/tasks/{root['id']}", headers=worker, json={'status':'review'}).status_code == 200
    assert client.patch(f"/tasks/{root['id']}", headers=boss, json={'status':'done'}).status_code == 200


@pytest.mark.parametrize('text,priority,day', [('Позвонить клиенту','medium',30),('СДЕЛАТЬ СЕГОДНЯ отчёт','critical',30),('Сделать завтра отчёт','high',1)])
def test_quick_task_dates(text, priority, day):
    _, actual, due = integrations.parse_quick_task(text, datetime(2026,11,30,23,30,tzinfo=ZoneInfo('Europe/Moscow')))
    assert actual.value == priority
    local = due.astimezone(ZoneInfo('Europe/Moscow'))
    assert local.day == day and local.hour == 23 and local.minute == 59


def test_quick_telegram_creation_dedup_and_group_protection(client, monkeypatch):
    monkeypatch.setattr(get_settings(), 'telegram_webhook_secret','audit-secret')
    monkeypatch.setattr(integrations,'_send_telegram',lambda *args, **kwargs: None)
    headers = olesya(client)
    code = client.post('/integrations/telegram/link',headers=headers).json()['deep_link'].split('start=')[1]
    url='/integrations/telegram/webhook/audit-secret'
    def post(text, update_id, kind='private'):
        return client.post(url,json={'update_id':update_id,'message':{'chat':{'id':71234,'type':kind},'from':{'id':71234},'text':text}})
    assert post('/start '+code,1,'group').status_code == 200
    assert not client.get('/integrations/telegram/status',headers=headers).json()['connected']
    assert post('/start '+code,2).status_code == 200
    assert post('Сделать сегодня проверку',3).status_code == 200
    assert post('Сделать сегодня проверку',3).status_code == 200
    assert post('Сделать сегодня из группы',4,'group').status_code == 200
    tasks=client.get('/tasks',headers=headers).json()
    found=[t for t in tasks if t['title']=='Сделать сегодня проверку']
    assert len(found)==1 and found[0]['priority']=='critical'
    assert found[0]['id'] in [t['id'] for t in client.get('/tasks?folder=telegram', headers=headers).json()]
    assert not any(t['title']=='Сделать сегодня из группы' for t in tasks)
    assert client.post('/integrations/telegram/webhook/wrong',json={}).status_code==404


def test_task_sort_order_and_creation_date(client):
    headers=leader(client)
    project=corporate_project(client,headers)
    ids=[]
    for priority,due in [('low','2027-01-01T10:00:00Z'),('critical','2027-01-03T10:00:00Z'),('high','2027-01-02T10:00:00Z')]:
        response=client.post('/tasks',headers=headers,json={'project_id':project['id'],'title':'Сортировка '+priority,'primary_assignee_id':user_id(client,headers),'priority':priority,'due_at':due})
        assert response.status_code==201,response.text
        ids.append(response.json()['id'])
    for sort,expected in [('urgency',[ids[1],ids[2],ids[0]]),('created',list(reversed(ids))),('deadline',ids[:1]+ids[2:]+ids[1:2])]:
        response=client.get('/tasks',headers=headers,params={'sort':sort})
        assert response.status_code==200
        rows=[t for t in response.json() if t['id'] in ids]
        assert [t['id'] for t in rows]==expected
        assert all(t['created_at'] for t in rows)
    assert client.get('/tasks?sort=invalid',headers=headers).status_code==422


def test_archived_root_blocks_subproject_task_mutation(client):
    headers=leader(client)
    root=corporate_project(client,headers)
    sub=client.post('/projects',headers=headers,json={'name':'Архивный филиал','parent_id':root['id']}).json()
    payload={'project_id':sub['id'],'title':'До архива','primary_assignee_id':user_id(client,headers)}
    task=client.post('/tasks',headers=headers,json=payload).json()
    assert client.patch(f"/projects/{root['id']}",headers=headers,json={'is_archived':True}).status_code==200
    assert client.post('/tasks',headers=headers,json=payload).status_code==409
    assert client.patch(f"/tasks/{task['id']}",headers=headers,json={'title':'После архива'}).status_code==409


def test_project_rejects_member_of_other_company(client):
    import asyncio
    from app.models import User, Organization
    from tests import conftest
    headers=leader(client)
    foreign_id=user_id(client,olesya(client))
    async def move():
        async with conftest.session_factory() as session:
            org=Organization(name='Другая компания')
            session.add(org)
            await session.flush()
            user=await session.get(User,foreign_id)
            user.organization_id=org.id
            await session.commit()
    asyncio.run(move())
    response=client.post('/projects',headers=headers,json={'name':'Не смешивать компании','member_ids':[foreign_id]})
    assert response.status_code==422,response.text
    project = corporate_project(client, headers)
    added = client.post(f"/projects/{project['id']}/members", headers=headers, json={'user_id': foreign_id})
    assert added.status_code == 422, added.text


def test_manager_can_edit_own_personal_task_and_archive_project(client):
    headers = olesya(client)
    project = client.post('/projects', headers=headers, json={'name': 'Personal owner', 'is_personal': True}).json()
    task = client.post('/tasks', headers=headers, json={'project_id': project['id'], 'title': 'Initial title', 'primary_assignee_id': user_id(client, headers)}).json()
    updated = client.patch(f"/tasks/{task['id']}", headers=headers, json={'title': 'Changed title', 'priority': 'high'})
    assert updated.status_code == 200, updated.text
    assert updated.json()['title'] == 'Changed title'
    assert client.patch(f"/projects/{project['id']}", headers=headers, json={'is_archived': True}).status_code == 200
    assert client.patch(f"/tasks/{task['id']}", headers=headers, json={'title': 'Blocked in archive'}).status_code == 409


def test_personal_project_member_cannot_manage_owner_project(client):
    owner, member = leader(client), maya(client)
    project = client.post('/projects', headers=owner, json={'name':'Private project','is_personal':True}).json()
    response = client.post(f"/projects/{project['id']}/members",headers=owner,json={'email':'maya@elite-task.ru'})
    assert response.status_code == 200, response.text
    assert client.patch(f"/projects/{project['id']}",headers=member,json={'is_archived':True}).status_code == 403
