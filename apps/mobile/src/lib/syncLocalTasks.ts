import { api } from "../api/client";
import { deleteLocalTask, getLocalTasks } from "./localTasks";

/**
 * Синхронизация локальных задач с сервером.
 *
 * Задача, созданная без интернета, живёт только на устройстве. Как только
 * связь появилась, переносим её в личный проект пользователя на сервере
 * (при необходимости создаём проект) и удаляем локальную копию.
 * Любая ошибка сети — выходим молча: задачи останутся локальными до следующего раза.
 *
 * Возвращает число синхронизированных задач.
 */
export async function syncLocalTasks(token: string, userId: number): Promise<number> {
  const tasks = await getLocalTasks(userId);
  if (!tasks.length) return 0;

  let projects;
  try {
    projects = await api.projects(token);
  } catch {
    return 0; // нет сети — остаются локальными
  }

  let personal = projects.find((project) => project.is_personal && !project.parent_id);
  if (!personal) {
    try {
      personal = await api.createProject(token, {
        name: "Личные задачи",
        description: "Задачи, синхронизированные с этого устройства",
        is_personal: true,
      });
    } catch {
      return 0;
    }
  }

  let synced = 0;
  for (const task of tasks) {
    try {
      await api.createTask(token, {
        project_id: personal.id,
        title: task.title,
        description: task.description,
        primary_assignee_id: userId,
        due_at: task.dueAt,
        priority: task.priority,
        status: task.status,
        estimate_minutes: task.estimateMinutes,
      });
      await deleteLocalTask(userId, task.id);
      synced += 1;
    } catch {
      // Сеть пропала посреди пачки — остальные дождутся следующей синхронизации.
      break;
    }
  }
  return synced;
}
