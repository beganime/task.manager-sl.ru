export type UserRole = "superadmin" | "leader" | "admin" | "chief_manager" | "manager" | "personal";
export type TaskStatus =
  | "new"
  | "in_progress"
  | "waiting"
  | "review"
  | "done"
  | "cancelled";
export type TaskPriority = "low" | "medium" | "high" | "critical";

export interface UserBrief {
  id: number;
  full_name: string;
  role: UserRole;
  /** Может отсутствовать у старого сервера — тогда считаем, что аватарки нет. */
  has_avatar?: boolean;
}

export interface User extends UserBrief {
  /** Email виден только leader/admin и самому пользователю. */
  email: string | null;
  is_active: boolean;
  manager_id: number | null;
}

export interface OrganizationTheme {
  id: number;
  name: string;
  primary_color: string;
  background_color: string;
  surface_color: string;
  text_color: string;
}

export interface Me extends User {
  show_cat_mascot?: boolean;
  email: string;
  timezone: string;
  reminder_time: string | null;
  reminder_enabled: boolean;
  workday_minutes: number;
  chat_muted?: boolean;
  last_seen_at?: string | null;
  is_superadmin?: boolean;
  /** Цветовая схема компании; у старого сервера поля нет — используем базовую палитру. */
  organization?: OrganizationTheme | null;
}

export interface MeUpdate {
  full_name?: string;
  timezone?: string;
  reminder_time?: string | null;
  reminder_enabled?: boolean;
  workday_minutes?: number;
  chat_muted?: boolean;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  user: Me;
}

export interface WsTicket {
  ticket: string;
  expires_in: number;
}

export interface Project {
  id: number;
  name: string;
  description: string;
  owner_id: number;
  is_archived: boolean;
  is_personal: boolean;
  color: string;
  /** Подпроект: id родителя (корень → подпроект → подподпроект). */
  parent_id?: number | null;
  member_ids: number[];
  created_at: string;
  updated_at: string;
}

export interface ProjectMessage {
  id: number;
  project_id: number;
  body: string;
  author: UserBrief;
  created_at: string;
}

export interface PresenceEntry {
  user: UserBrief;
  last_seen_at: string | null;
  online: boolean;
  telegram_connected: boolean;
  /** Открытые задачи сотрудника; у старого сервера поля нет. */
  open_tasks?: number;
}

export interface TaskFolder { id: number; name: string; }

export interface TaskListItem {
  folder_id?: number | null;
  created_at: string;
  id: number;
  project_id: number;
  project_name: string;
  title: string;
  status: TaskStatus;
  priority: TaskPriority;
  due_at: string | null;
  primary_assignee: UserBrief;
  is_favorite: boolean;
  is_hidden: boolean;
  estimate_minutes: number | null;
  completed_at: string | null;
  updated_at: string;
  tags: string[];
}

export interface ChecklistItem {
  id: number;
  title: string;
  is_done: boolean;
  position: number;
}

export interface AuthorEntry {
  id: number;
  body: string;
  author: UserBrief;
  created_at: string;
}

export interface Activity {
  id: number;
  action: string;
  details: Record<string, unknown>;
  actor: UserBrief;
  created_at: string;
}

export interface Attachment {
  id: number;
  original_name: string;
  content_type: string;
  size: number;
  created_at: string;
}

export interface TaskDetail {
  can_close?: boolean;
  id: number;
  project_id: number;
  project_name: string;
  parent_task_id: number | null;
  creator: UserBrief;
  primary_assignee: UserBrief;
  collaborators: UserBrief[];
  title: string;
  description: string;
  status: TaskStatus;
  priority: TaskPriority;
  due_at: string | null;
  waiting_reason: string | null;
  overdue_reason: string | null;
  overdue_reason_updated_at: string | null;
  is_favorite: boolean;
  is_hidden: boolean;
  estimate_minutes: number | null;
  completed_at: string | null;
  checklist: ChecklistItem[];
  notes: AuthorEntry[];
  comments: AuthorEntry[];
  activities: Activity[];
  attachments: Attachment[];
  created_at: string;
  updated_at: string;
  tags: string[];
  my_progress_count: number;
  progress_by_employee: Array<{ user_id: number; full_name: string; count: number }>;
}

export interface Workload {
  workday_minutes: number;
  ritual_minutes: number;
  free_minutes: number;
  planned_minutes: number;
  deadlines_today: number;
  overloaded: boolean;
  percent: number;
  message: string | null;
}

export interface OverloadReport {
  id: number;
  manager: UserBrief;
  workload_percent: number;
  planned_minutes: number;
  capacity_minutes: number;
  tasks: TaskListItem[];
  created_at: string;
}

export interface VoiceTaskDraft {
  source_text: string;
  title: string;
  due_date: string | null;
  priority: TaskPriority;
  tags: string[];
  warnings: string[];
}

export interface Dashboard {
  today: number;
  overdue: number;
  waiting: number;
  done_this_week: number;
  priorities: TaskListItem[];
  local_date: string | null;
  timezone: string | null;
  workload: Workload | null;
}

export interface TeamSummary {
  user: UserBrief;
  total: number;
  in_progress: number;
  overdue: number;
  waiting: number;
}

export type NotificationKind = "assigned" | "comment" | "deadline" | "status" | "mention" | "event" | "overload" | "overdue" | "chat";

export interface NotificationItem {
  id: number;
  task_id: number | null;
  project_id?: number | null;
  kind: NotificationKind;
  title: string;
  body: string;
  is_read: boolean;
  created_at: string;
}

export interface SearchResponse {
  tasks: TaskListItem[];
  projects: Project[];
  users: User[];
}

export interface Routine {
  id: number;
  title: string;
  icon: string;
  color: string;
  duration_minutes: number;
  position: number;
  done: boolean;
  streak: number;
}

export interface RoutineDay {
  day: string;
  done: number;
  total: number;
}

export interface Ritual {
  day: string;
  timezone: string;
  routines: Routine[];
  total_minutes: number;
  done_minutes: number;
  streak: number;
  best_streak: number;
  week: RoutineDay[];
  reminder_time: string | null;
  reminder_enabled: boolean;
}

export interface RoutineInput {
  title: string;
  icon: string;
  color: string;
  duration_minutes: number;
}

export type DateCalcMode = "calendar" | "business";

export interface DateCalcResult {
  start_date: string;
  result_date: string;
  days: number;
  mode: DateCalcMode;
  weekday: number;
  calendar_days: number;
  business_days: number;
  timezone: string;
}

export interface CalendarItem {
  kind: "event" | "task" | "local_task";
  id: number;
  title: string;
  day: string;
  starts_at: string;
  ends_at: string | null;
  all_day: boolean;
  color: string;
  project_id: number | null;
  project_name: string | null;
  task_id: number | null;
  local_task_id?: string | null;
  scope?: "personal" | "project" | "company" | null;
  status?: TaskStatus | null;
  priority?: TaskPriority | null;
}

export interface CalendarRange {
  from_date: string;
  to_date: string;
  timezone: string;
  items: CalendarItem[];
}

export interface CalendarEvent {
  id: number;
  owner_id: number;
  project_id: number | null;
  project_name: string | null;
  task_id: number | null;
  scope: "personal" | "project" | "company";
  title: string;
  description: string;
  starts_at: string;
  ends_at: string | null;
  all_day: boolean;
  color: string;
  can_edit: boolean;
  created_at: string;
}

export interface EventInput {
  title: string;
  description?: string;
  starts_at: string;
  ends_at?: string | null;
  all_day: boolean;
  project_id?: number | null;
  scope?: "personal" | "project" | "company";
  color?: string | null;
}

export const statusLabels: Record<TaskStatus, string> = {
  new: "Новая",
  in_progress: "В работе",
  waiting: "Ожидание",
  review: "На проверке",
  done: "Выполнена",
  cancelled: "Отменена",
};

export const priorityLabels: Record<TaskPriority, string> = {
  low: "Низкий",
  medium: "Средний",
  high: "Высокий",
  critical: "Критический",
};

export interface BulkTaskCreateInput {
  project_id: number;
  title: string;
  description?: string;
  assignee_ids: number[];
  due_at?: string | null;
  priority?: TaskPriority;
  estimate_minutes?: number | null;
  tags?: string[];
}

export type RecurringInterval = "daily" | "weekly";

export interface RecurringTemplateCreateInput extends BulkTaskCreateInput {
  interval: RecurringInterval;
  next_run_at?: string | null;
}

export interface RecurringTemplate {
  id: number;
  project_id: number;
  creator_id: number;
  title: string;
  description: string;
  priority: TaskPriority;
  assignee_ids: number[];
  estimate_minutes: number | null;
  tags: string[];
  interval: RecurringInterval;
  next_run_at: string;
  is_active: boolean;
  created_at: string;
}

export const roleLabels: Record<UserRole, string> = {
  superadmin: "Суперадмин платформы",
  leader: "Руководитель",
  admin: "Администратор",
  chief_manager: "Главный менеджер",
  manager: "Менеджер",
  personal: "Личный аккаунт",
};

export function isCompanyManager(role: UserRole | undefined): boolean {
  return role === "superadmin" || role === "leader" || role === "admin" || role === "chief_manager";
}

/** Страница активности и задачи других сотрудников — только руководителю и администратору. */
export function canViewTeamActivity(role: UserRole | undefined): boolean {
  return role === "superadmin" || role === "leader" || role === "admin";
}

export interface FinanceAccess {
  view_ledger: boolean;
  post_income: boolean;
  post_expense: boolean;
}

export type EntryKind = "income" | "expense";

export interface FinanceInput {
  request_key: string;
  kind: EntryKind;
  amount: string;
  business_date: string;
  category: string;
  note: string;
}

export interface FinanceEntry extends Omit<FinanceInput, "request_key"> {
  payroll_id?: number | null;
  voided_at: string | null;
  voided_by_name: string | null;
  void_reason: string | null;
  id: number;
  author_name: string;
  created_at: string;
}

export interface CompanyLedger {
  currency: "TMT";
  income: string | null;
  expense: string | null;
  balance: string | null;
  entries: FinanceEntry[];
  next_before: number | null;
}

export type PayKind = "salary" | "advance" | "bonus" | "overtime" | "transfer";
export type PayMethod = "cash" | "card";
export type PayAction = "issue" | "cancel" | "receive" | "dispute" | "confirm_late" | "return";
export interface PayInput {
  recipient_id: number;
  kind: PayKind;
  method: PayMethod;
  amount: string;
  pay_day: string | null;
}
export interface StaffPayment extends Omit<PayInput, "pay_day"> {
  id: number;
  pay_day: string;
  recipient_name: string;
  issuer_id: number | null;
  issuer_name: string | null;
  status: "scheduled" | "pending" | "received" | "disputed" | "returned" | "cancelled";
  issued_at: string | null;
  disputed_at: string | null;
  closed_at: string | null;
}
export interface WalletSummary { balance: string; pending: number; can_payroll: boolean }
export interface PayPage { items: StaffPayment[]; next_before: number | null }
export interface PayDay {day: string; count: number}
export interface PayMember {id: number; full_name: string}
