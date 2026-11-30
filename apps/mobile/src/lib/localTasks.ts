import { getPreference, setPreference } from "./storage";
import type { TaskPriority, TaskStatus } from "../types";

export interface LocalTask {
  id: string;
  ownerUserId: number;
  title: string;
  description: string;
  dueAt: string | null;
  priority: TaskPriority;
  estimateMinutes: number | null;
  status: Extract<TaskStatus, "new" | "in_progress" | "done">;
  createdAt: string;
  updatedAt: string;
}

const key = (userId: number) => `elite-task:local-tasks:v1:${userId}`;

export async function getLocalTasks(userId: number): Promise<LocalTask[]> {
  const raw = await getPreference(key(userId));
  if (!raw) return [];
  try {
    const value: unknown = JSON.parse(raw);
    return Array.isArray(value)
      ? value.filter((item): item is LocalTask => Boolean(item && typeof item === "object" && "id" in item))
      : [];
  } catch {
    return [];
  }
}

export async function saveLocalTask(
  userId: number,
  input: Omit<LocalTask, "id" | "ownerUserId" | "createdAt" | "updatedAt">,
  existingId?: string,
): Promise<LocalTask> {
  const tasks = await getLocalTasks(userId);
  const now = new Date().toISOString();
  const current = existingId ? tasks.find((item) => item.id === existingId) : undefined;
  const task: LocalTask = {
    ...input,
    id: current?.id ?? `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`,
    ownerUserId: userId,
    createdAt: current?.createdAt ?? now,
    updatedAt: now,
  };
  const next = current ? tasks.map((item) => (item.id === current.id ? task : item)) : [task, ...tasks];
  await setPreference(key(userId), JSON.stringify(next));
  return task;
}

export async function deleteLocalTask(userId: number, taskId: string): Promise<void> {
  const tasks = await getLocalTasks(userId);
  await setPreference(key(userId), JSON.stringify(tasks.filter((item) => item.id !== taskId)));
}
