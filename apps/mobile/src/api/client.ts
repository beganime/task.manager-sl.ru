import type {
  PayInput, PayAction, StaffPayment, WalletSummary, PayPage, PayDay, PayMember,
  Attachment,
  AuthorEntry,
  BulkTaskCreateInput,
  CalendarEvent,
  CalendarRange,
  ChecklistItem,
  Dashboard,
  CompanyLedger, FinanceAccess, FinanceEntry, FinanceInput,
  DateCalcMode,
  DateCalcResult,
  EventInput,
  Me,
  MeUpdate,
  NotificationItem,
  OrganizationTheme,
  OverloadReport,
  PresenceEntry,
  Project,
  ProjectMessage,
  RecurringTemplate,
  RecurringTemplateCreateInput,
  Ritual,
  Routine,
  RoutineInput,
  SearchResponse,
  TaskDetail,
  TaskListItem,
  TaskFolder,
  TaskPriority,
  TaskStatus,
  TeamSummary,
  TokenResponse,
  User,
  VoiceTaskDraft,
  WsTicket,
} from "../types";
import { Platform } from "react-native";

const runtimeWebOrigin =
  Platform.OS === "web" && typeof window !== "undefined" ? window.location.origin : null;

export const API_URL = (
  process.env.EXPO_PUBLIC_API_URL ?? runtimeWebOrigin ?? "https://task.manager-sl.ru"
).replace(/\/$/, "");

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/**
 * Глобальный обработчик 401: протухший или отозванный токен (смена пароля,
 * «выйти со всех устройств») сразу разлогинивает пользователя, а не оставляет
 * его на экране с бесконечными ошибками.
 */
type UnauthorizedHandler = (failedToken: string) => Promise<string | null>;
let unauthorizedHandler: UnauthorizedHandler | null = null;

export function setUnauthorizedHandler(handler: UnauthorizedHandler | null): void {
  unauthorizedHandler = handler;
}

function errorMessage(status: number, body: unknown): string {
  if (status === 429) return "Слишком много попыток. Подождите немного и попробуйте снова";
  if (body && typeof body === "object" && "detail" in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((item) => (item && typeof item === "object" && "msg" in item ? String((item as { msg: unknown }).msg) : ""))
        .filter(Boolean)
        .join("; ");
    }
  }
  return `Ошибка сервера ${status}`;
}

async function request<T>(
  path: string,
  token?: string | null,
  options: RequestInit = {},
  allowRefresh = true,
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...options,
      headers: {
        Accept: "application/json",
        ...(options.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...options.headers,
      },
    });
  } catch {
    throw new ApiError("Нет связи с сервером. Проверьте подключение", 0);
  }
  if (!response.ok) {
    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      body = null;
    }
    if (response.status === 401 && token && allowRefresh && unauthorizedHandler) {
      const refreshedToken = await unauthorizedHandler(token);
      if (refreshedToken) return request<T>(path, refreshedToken, options, false);
    }
    throw new ApiError(errorMessage(response.status, body), response.status);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

const json = (method: string, payload?: unknown): RequestInit => ({
  method,
  ...(payload === undefined ? {} : { body: JSON.stringify(payload) }),
});

export interface TaskCreateInput {
  project_id: number;
  title: string;
  description: string;
  primary_assignee_id: number;
  collaborator_ids?: number[];
  parent_task_id?: number | null;
  due_at?: string | null;
  priority?: TaskPriority;
  status?: TaskStatus;
  estimate_minutes?: number | null;
  tags?: string[];
}

export type TaskUpdateInput = Partial<{
  title: string;
  description: string;
  primary_assignee_id: number;
  collaborator_ids: number[];
  due_at: string | null;
  priority: TaskPriority;
  status: TaskStatus;
  waiting_reason: string | null;
  overdue_reason: string | null;
  is_favorite: boolean;
  estimate_minutes: number;
  tags: string[];
}>;

const walletUrl = "/organizations/current/wallet";
export const api = {
  wallet: (token: string) => request<WalletSummary>(walletUrl, token),
  payCalendar: (token: string, start: string, end: string) =>
    request<PayDay[]>(`${walletUrl}/calendar?start=${start}&end=${end}`, token),
  payMembers: (token: string, term: string) =>
    request<PayMember[]>(`${walletUrl}/members?q=${encodeURIComponent(term)}`, token),
  payHistory: (token: string, day?: string, pending = false, before?: number) =>
    request<PayPage>(`${walletUrl}/payments?pending_only=${pending}${day ? "&day=" + day : ""}${before ? "&before=" + before : ""}`, token),
  createPayment: (token: string, input: PayInput, request_key: string) =>
    request<StaffPayment>(walletUrl + "/payments", token, json("POST", {...input, request_key})),
  payAction: (token: string, id: number, action: PayAction) =>
    request<StaffPayment>(`${walletUrl}/payments/${id}/${action}`, token, json("POST")),

  financeAccess: (token: string) => request<FinanceAccess>("/organizations/current/finance/access", token),
  companyLedger: (token: string, before?: number) =>
    request<CompanyLedger>(`/organizations/current/finance${before ? "?before=" + before : ""}`, token),
  voidFinanceEntry: (token: string, id: number, reason: string) =>
    request<FinanceEntry>(`/organizations/current/finance/entries/${id}/void`, token, json("POST", {reason})),
  postFinanceEntry: (token: string, data: FinanceInput) =>
    request<FinanceEntry>("/organizations/current/finance/entries", token, json("POST", data)),
  // --- авторизация и профиль ---
  login: (email: string, password: string, timezone: string) =>
    request<TokenResponse>("/auth/login", null, json("POST", { email, password, timezone })),
  register: (payload: { email: string; password: string; full_name: string; timezone: string }) =>
    request<TokenResponse>("/auth/register", null, json("POST", payload)),
  refreshSession: (refreshToken: string) =>
    request<TokenResponse>("/auth/refresh", null, json("POST", { refresh_token: refreshToken })),
  extendSession: (token: string) => request<TokenResponse>("/auth/session", token, json("POST")),
  me: (token: string) => request<Me>("/auth/me", token),
  updateMe: (token: string, payload: MeUpdate) => request<Me>("/auth/me", token, json("PATCH", payload)),
  changePassword: (token: string, currentPassword: string, newPassword: string) =>
    request<TokenResponse>(
      "/auth/change-password",
      token,
      json("POST", { current_password: currentPassword, new_password: newPassword }),
    ),
  logoutAll: (token: string) => request<void>("/auth/logout-all", token, json("POST")),
  deleteAccount: (token: string) => request<void>("/auth/me", token, json("DELETE")),
  wsTicket: (token: string) => request<WsTicket>("/auth/ws-ticket", token, json("POST")),
  registerPushToken: (token: string, pushToken: string, platform: "ios" | "android") =>
    request<void>("/devices/push-token", token, json("POST", { token: pushToken, platform })),
  unregisterPushToken: (token: string, pushToken: string, platform: "ios" | "android") =>
    request<void>("/devices/push-token", token, json("DELETE", { token: pushToken, platform })),

  // --- люди и проекты ---
  users: (token: string) => request<User[]>("/users", token),
  dashboard: (token: string) => request<Dashboard>("/dashboard/my-day", token),
  projects: (token: string, includeArchived = false) =>
    request<Project[]>(`/projects${includeArchived ? "?include_archived=true" : ""}`, token),
  project: (token: string, projectId: number) => request<Project>(`/projects/${projectId}`, token),
  projectTasks: (token: string, projectId: number) => request<TaskListItem[]>(`/projects/${projectId}/tasks`, token),
  projectMembers: (token: string, projectId: number) => request<User[]>(`/projects/${projectId}/members`, token),
  createProject: (
    token: string,
    payload: { name: string; description: string; is_personal?: boolean; color?: string; parent_id?: number },
  ) => request<Project>("/projects", token, json("POST", payload)),
  projectMessages: (token: string, projectId: number, afterId = 0) =>
    request<ProjectMessage[]>(`/projects/${projectId}/messages?after_id=${afterId}`, token),
  sendProjectMessage: (token: string, projectId: number, body: string) =>
    request<ProjectMessage>(`/projects/${projectId}/messages`, token, json("POST", { body })),
  updateProject: (
    token: string,
    projectId: number,
    payload: Partial<{ name: string; description: string; is_archived: boolean; color: string }>,
  ) => request<Project>(`/projects/${projectId}`, token, json("PATCH", payload)),
  addProjectMember: (token: string, projectId: number, member: { user_id: number } | { email: string }) =>
    request<Project>(`/projects/${projectId}/members`, token, json("POST", member)),
  removeProjectMember: (token: string, projectId: number, userId: number) =>
    request<void>(`/projects/${projectId}/members/${userId}`, token, json("DELETE")),
  updateOrganization: (
    token: string,
    orgId: number,
    payload: Partial<Pick<OrganizationTheme, "primary_color" | "background_color" | "surface_color" | "text_color">>,
  ) => request<OrganizationTheme>(`/organizations/${orgId}`, token, json("PATCH", payload)),
  createTasksBulk: (token: string, payload: BulkTaskCreateInput) =>
    request<TaskDetail[]>("/tasks/bulk", token, json("POST", payload)),
  recurringTemplates: (token: string) => request<RecurringTemplate[]>("/recurring", token),
  createRecurringTemplate: (token: string, payload: RecurringTemplateCreateInput) =>
    request<RecurringTemplate>("/recurring", token, json("POST", payload)),
  deleteRecurringTemplate: (token: string, templateId: number) =>
    request<void>(`/recurring/${templateId}`, token, json("DELETE")),

  // --- задачи ---
  folders: (token: string) => request<TaskFolder[]>("/tasks/folders", token),
  createFolder: (token: string, name: string) => request<TaskFolder>("/tasks/folders", token, json("POST", { name })),
  renameFolder: (token: string, id: number, name: string) => request<TaskFolder>(`/tasks/folders/${id}`, token, json("PATCH", { name })),
  deleteFolder: (token: string, id: number) => request<void>(`/tasks/folders/${id}`, token, json("DELETE")),
  moveTask: (token: string, id: number, folder_id: number | null) => request<void>(`/tasks/${id}/folder`, token, json("PATCH", { folder_id })),
  tasks: (token: string, view: string, sort = "urgency", folder = "all") => request<TaskListItem[]>(`/tasks?view=${encodeURIComponent(view)}&sort=${encodeURIComponent(sort)}&folder=${encodeURIComponent(folder)}`, token),
  task: (token: string, taskId: number) => request<TaskDetail>(`/tasks/${taskId}`, token),
  updateTaskProgress: (token: string, taskId: number, delta: -1 | 1) => request<TaskDetail>(`/tasks/${taskId}/progress/${delta}`, token, json("POST")),
  createTask: (token: string, payload: TaskCreateInput) => request<TaskDetail>("/tasks", token, json("POST", payload)),
  updateTask: (token: string, taskId: number, payload: TaskUpdateInput) =>
    request<TaskDetail>(`/tasks/${taskId}`, token, json("PATCH", payload)),
  deleteTask: (token: string, taskId: number) => request<void>(`/tasks/${taskId}`, token, json("DELETE")),
  hideTask: (token: string, taskId: number) => request<void>(`/tasks/${taskId}/hide`, token, json("POST")),
  unhideTask: (token: string, taskId: number) => request<void>(`/tasks/${taskId}/unhide`, token, json("POST")),
  updateChecklist: (token: string, taskId: number, itemId: number, isDone: boolean) =>
    request<ChecklistItem>(`/tasks/${taskId}/checklist/${itemId}`, token, json("PATCH", { is_done: isDone })),
  addChecklist: (token: string, taskId: number, title: string, position: number) =>
    request<ChecklistItem>(`/tasks/${taskId}/checklist`, token, json("POST", { title, position })),
  deleteChecklist: (token: string, taskId: number, itemId: number) =>
    request<void>(`/tasks/${taskId}/checklist/${itemId}`, token, json("DELETE")),
  subtasks: (token: string, taskId: number) => request<TaskListItem[]>(`/tasks/${taskId}/subtasks`, token),
  addNote: (token: string, taskId: number, body: string) =>
    request<AuthorEntry>(`/tasks/${taskId}/notes`, token, json("POST", { body })),
  addComment: (token: string, taskId: number, body: string) =>
    request<AuthorEntry>(`/tasks/${taskId}/comments`, token, json("POST", { body })),
  uploadAttachment: (token: string, taskId: number, file: { uri: string; name: string; mimeType: string; file?: File }) => {
    const formData = new FormData();
    if (file.file) {
      // В браузере DocumentPicker отдаёт настоящий File.
      formData.append("file", file.file, file.name);
    } else {
      formData.append("file", { uri: file.uri, name: file.name, type: file.mimeType } as unknown as Blob);
    }
    return request<Attachment>(`/tasks/${taskId}/attachments`, token, { method: "POST", body: formData });
  },

  // --- команда, уведомления, поиск ---
  team: (token: string) => request<TeamSummary[]>("/team/summary", token),
  teamTasks: (token: string, userId: number) => request<TaskListItem[]>(`/team/${userId}/tasks`, token),
  teamPresence: (token: string) => request<PresenceEntry[]>("/team/presence", token),
  uploadAvatar: (token: string, file: { uri: string; name: string; mimeType: string; file?: File }) => {
    const formData = new FormData();
    if (file.file) {
      formData.append("file", file.file, file.name);
    } else {
      formData.append("file", { uri: file.uri, name: file.name, type: file.mimeType } as unknown as Blob);
    }
    return request<Me>("/users/me/avatar", token, { method: "POST", body: formData });
  },
  assignManager: (token: string, userId: number, managerId: number | null) =>
    request<User>(`/team/${userId}/manager`, token, json("PATCH", { manager_id: managerId })),
  notifications: (token: string) => request<NotificationItem[]>("/notifications", token),
  markNotificationRead: (token: string, notificationId: number) =>
    request<NotificationItem>(`/notifications/${notificationId}/read`, token, json("POST")),
  markAllNotificationsRead: (token: string) => request<void>("/notifications/read-all", token, json("POST")),
  telegramStatus: (token: string) =>
    request<{ connected: boolean; username: string | null }>("/integrations/telegram/status", token),
  telegramLink: (token: string) =>
    request<{ bot_username: string; deep_link: string; expires_at: string }>(
      "/integrations/telegram/link",
      token,
      json("POST"),
    ),
  search: (token: string, query: string) =>
    request<SearchResponse>(`/search?query=${encodeURIComponent(query)}`, token),

  overloadReport: (token: string, taskIds: number[]) =>
    request<OverloadReport>("/tasks/overload-report", token, json("POST", { task_ids: taskIds })),
  voiceTaskDraft: (token: string, projectId: number, text: string) =>
    request<VoiceTaskDraft>("/tasks/voice-parse", token, json("POST", { project_id: projectId, text })),

  // --- утренний ритуал ---
  ritual: (token: string, day?: string) =>
    request<Ritual>(`/routines${day ? `?day=${encodeURIComponent(day)}` : ""}`, token),
  createRoutine: (token: string, payload: RoutineInput) => request<Routine>("/routines", token, json("POST", payload)),
  updateRoutine: (token: string, routineId: number, payload: Partial<RoutineInput>) =>
    request<Ritual>(`/routines/${routineId}`, token, json("PATCH", payload)),
  deleteRoutine: (token: string, routineId: number) => request<void>(`/routines/${routineId}`, token, json("DELETE")),
  checkRoutine: (token: string, routineId: number, day: string) =>
    request<Ritual>(`/routines/${routineId}/check`, token, json("POST", { day })),
  uncheckRoutine: (token: string, routineId: number, day: string) =>
    request<Ritual>(`/routines/${routineId}/check?day=${encodeURIComponent(day)}`, token, json("DELETE")),

  // --- календарь ---
  calendar: (token: string, from: string, to: string) =>
    request<CalendarRange>(`/calendar?from=${from}&to=${to}`, token),
  calculateDate: (token: string, payload: { start_date: string; days: number; mode: DateCalcMode }) =>
    request<DateCalcResult>("/calendar/calculate", token, json("POST", payload)),
  createEvent: (token: string, payload: EventInput) =>
    request<CalendarEvent>("/calendar/events", token, json("POST", payload)),
  event: (token: string, eventId: number) => request<CalendarEvent>(`/calendar/events/${eventId}`, token),
  deleteEvent: (token: string, eventId: number) => request<void>(`/calendar/events/${eventId}`, token, json("DELETE")),
};

export function websocketUrl(ticket: string): string {
  const base = API_URL.replace(/^http/, "ws");
  return `${base}/notifications/ws?ticket=${encodeURIComponent(ticket)}`;
}

/**
 * URL аватарки пользователя. Токен в query нужен, потому что <Image>
 * не на всех платформах умеет слать Authorization-заголовок.
 * version — любая меняющаяся метка, чтобы сбросить кэш после смены фото.
 */
export function avatarUrl(userId: number, token: string, version?: string | number): string {
  const suffix = version ? `&v=${encodeURIComponent(String(version))}` : "";
  return `${API_URL}/users/${userId}/avatar?token=${encodeURIComponent(token)}${suffix}`;
}
