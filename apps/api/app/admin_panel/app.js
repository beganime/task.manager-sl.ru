const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];

const state = {
  token: localStorage.getItem("elite-admin-token") || "",
  me: null,
  analytics: null,
  users: [],
  projects: [],
  tasks: [],
  integrationKeys: [],
  testers: [],
  orgs: [],
  view: "overview",
  modalSubmit: null,
};

const roleLabels = { superadmin: "Суперадмин платформы", leader: "Руководитель", admin: "Администратор", chief_manager: "Главный менеджер", manager: "Сотрудник", personal: "Личный" };
const statusLabels = { new: "Новая", in_progress: "В работе", waiting: "Ожидание", review: "На проверке", done: "Выполнена", cancelled: "Отменена" };
const priorityLabels = { low: "Низкий", medium: "Средний", high: "Высокий", critical: "Критический" };

function esc(value) {
  return String(value ?? "").replace(/[&<>'"]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#39;", '"': "&quot;" })[char]);
}

function formatDate(value, withTime = false) {
  if (!value) return "—";
  return new Intl.DateTimeFormat("ru-RU", withTime ? { dateStyle: "medium", timeStyle: "short" } : { dateStyle: "medium" }).format(new Date(value));
}

function toInputDate(value) {
  if (!value) return "";
  const date = new Date(value);
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 16);
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {
      Accept: "application/json",
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...(state.token ? { Authorization: `Bearer ${state.token}` } : {}),
      ...options.headers,
    },
  });
  if (response.status === 401) {
    logout(false);
    throw new Error("Сессия завершена. Войдите снова.");
  }
  if (!response.ok) {
    let body = null;
    try { body = await response.json(); } catch { body = null; }
    const detail = body?.detail;
    const message = typeof detail === "string"
      ? detail
      : Array.isArray(detail)
        ? detail.map((item) => item.msg).filter(Boolean).join("; ")
        : `Ошибка сервера ${response.status}`;
    throw new Error(message);
  }
  if (response.status === 204) return null;
  return response.json();
}

function toast(message, danger = false) {
  const element = $("#toast");
  element.textContent = message;
  element.style.background = danger ? "#c94e4e" : "#2f7d5b";
  element.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { element.hidden = true; }, 3500);
}

function logout(showMessage = true) {
  state.token = "";
  state.me = null;
  localStorage.removeItem("elite-admin-token");
  $("#admin-app").hidden = true;
  $("#login-view").hidden = false;
  if (showMessage) toast("Вы вышли из панели");
}

async function authenticate(email, password) {
  const response = await api("/auth/login", {
    method: "POST",
    body: JSON.stringify({
      email,
      password,
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    }),
  });
  if (!response.user.is_superadmin && !["leader", "admin"].includes(response.user.role)) throw new Error("Недостаточно прав для административной панели");
  state.token = response.access_token;
  state.me = response.user;
  localStorage.setItem("elite-admin-token", state.token);
}

async function startApp() {
  if (!state.me) state.me = await api("/auth/me");
  if (!state.me.is_superadmin && !["leader", "admin"].includes(state.me.role)) {
    logout(false);
    throw new Error("Недостаточно прав для административной панели");
  }
  $("#login-view").hidden = true;
  $("#admin-app").hidden = false;
  $("#sidebar-user").innerHTML = `<strong>${esc(state.me.full_name)}</strong><span>${esc(roleLabels[state.me.role])} · ${esc(state.me.email)}</span>`;
  // Управление компаниями доступно только суперадминистратору платформы.
  if ($("#nav-orgs")) $("#nav-orgs").hidden = !state.me.is_superadmin;
  for (const item of $$(".nav-item")) item.hidden = !state.me.is_superadmin && !["users", "roles"].includes(item.dataset.view);
  if (!state.me.is_superadmin) {
    setView("users");
    await loadUsers();
    return;
  }
  setView("overview");
  await Promise.all([loadUsers(), loadProjects(), loadAnalytics()]);
  if (state.me.is_superadmin) state.orgs = await api("/organizations");
}

function setView(view) {
  state.view = view;
  $$(".nav-item").forEach((item) => item.classList.toggle("active", item.dataset.view === view));
  $$(".view").forEach((item) => item.classList.toggle("active", item.id === `view-${view}`));
  const titles = {
    overview: ["Контроль бизнеса", "Аналитический обзор"],
    roles: ["Моя компания", "Должности и доступ к счёту"],
    users: ["Оргструктура", "Пользователи и доступ"],
    projects: ["Портфель", "Корпоративные проекты"],
    tasks: ["Исполнение", "Все корпоративные задачи"],
    integrations: ["Автоматизация", "Интеграции и API-доступ"],
    notifications: ["Коммуникации", "Доставка уведомлений"],
    orgs: ["Платформа", "Компании и фирменные темы"],
    testers: ["Продажи", "Заявки на покупку"],
  };
  $("#page-eyebrow").textContent = titles[view][0];
  $("#page-title").textContent = titles[view][1];
  if (view === "roles") void loadJobRoles().catch(error => toast(error.message, true));
  if (view === "tasks") void loadTasks();
  if (view === "integrations") void loadIntegrationKeys();
  if (view === "notifications") void loadNotifications();
  if (view === "orgs") void loadOrgs();
  if (view === "testers") void loadTesters();
}

async function loadOrgs() {
  const orgs = await api("/organizations");
  state.orgs = orgs;
  const swatch = (color, label) => `<span title="${esc(label)}" style="display:inline-block;width:18px;height:18px;border-radius:6px;background:${esc(color)};border:1px solid rgba(0,0,0,.15)"></span>`;
  $("#orgs-table").innerHTML = orgs.length
    ? orgs.map((org) => `<tr><td><div class="person"><strong>${esc(org.name)}</strong></div></td><td><div style="display:flex;gap:6px">${swatch(org.primary_color, "Акцент")}${swatch(org.background_color, "Фон")}${swatch(org.surface_color, "Карточки")}${swatch(org.text_color, "Текст")}</div></td><td>${formatDate(org.created_at)}</td><td><div class="row-actions"><button data-action="edit-org" data-id="${org.id}">Изменить</button></div></td></tr>`).join("")
    : `<tr><td colspan="4" class="empty">Компаний пока нет</td></tr>`;
}

function orgModal(org = null) {
  openModal(org ? "Изменить компанию" : "Новая компания", `
    <label class="wide">Название<input name="name" value="${esc(org?.name || "")}" required minlength="2"></label>
    <label>Акцентный цвет<input name="primary_color" type="color" value="${esc(org?.primary_color || "#F07A2B")}"></label>
    <label>Фон приложения<input name="background_color" type="color" value="${esc(org?.background_color || "#F7F4F0")}"></label>
    <label>Фон карточек<input name="surface_color" type="color" value="${esc(org?.surface_color || "#FFFFFF")}"></label>
    <label>Цвет текста<input name="text_color" type="color" value="${esc(org?.text_color || "#231A15")}"></label>
    <p class="muted wide">После создания компании добавьте её первого сотрудника с ролью «Руководитель» в разделе «Пользователи» — он настроит остальное сам.</p>
  `, async (form) => {
    const data = Object.fromEntries(new FormData(form));
    await api(org ? `/organizations/${org.id}` : "/organizations", { method: org ? "PATCH" : "POST", body: JSON.stringify(data) });
    closeModal(); await loadOrgs(); toast(org ? "Компания обновлена" : "Компания создана");
  }, org ? "Сохранить" : "Создать");
}

async function loadNotifications() {
  const [telegram, deliveries] = await Promise.all([
    api("/admin/telegram-status"),
    api("/admin/push-deliveries?limit=200"),
  ]);
  $("#telegram-status-table").innerHTML = telegram.length
    ? telegram.map((item) => `<tr><td><div class="person"><strong>${esc(item.user.full_name)}</strong></div></td><td><span class="badge">${esc(roleLabels[item.user.role])}</span></td><td><span class="badge ${item.telegram_connected ? "green" : "gray"}">${item.telegram_connected ? "Подключён" : "Не подключён"}</span></td></tr>`).join("")
    : `<tr><td colspan="3" class="empty">Сотрудников пока нет</td></tr>`;
  const channelLabels = { expo: "Push", telegram: "Telegram" };
  const statusLabels = { sent: ["Доставлено", "green"], failed: ["Ошибка", "red"], skipped: ["Пропущено", "gray"] };
  $("#deliveries-table").innerHTML = deliveries.length
    ? deliveries.map((item) => {
      const [statusLabel, tone] = statusLabels[item.status] || [item.status, "gray"];
      return `<tr><td>${formatDate(item.created_at, true)}</td><td>${esc(item.user_name)}</td><td>${esc(channelLabels[item.channel] || item.channel)}</td><td><span class="badge ${tone}">${esc(statusLabel)}</span></td><td>${esc(item.title)}</td><td class="muted">${esc(item.detail || "—")}</td></tr>`;
    }).join("")
    : `<tr><td colspan="6" class="empty">Уведомления ещё не отправлялись</td></tr>`;
}

async function loadTesters() {
  state.testers = await api("/admin/purchases");
  $("#testers-table").innerHTML = state.testers.map(order => `<tr><td>${esc(order.company)}</td><td>${esc(order.contact)}<br>${esc(order.email)}</td><td>${order.seats}</td><td>${formatDate(order.created_at)}</td><td>${order.organization_id ? esc(order.contract) : "Ожидает встречи"}</td><td>${order.organization_id ? "Подключена" : `<button data-action="activate" data-id="${order.id}">Подтвердить оплату</button>`}</td></tr>`).join("") || '<tr><td colspan="6">Заявок пока нет</td></tr>';
}

async function loadAnalytics() {
  if (!state.me?.is_superadmin) return;
  if (!state.me?.is_superadmin) return;
  state.analytics = await api("/admin/analytics");
  renderAnalytics();
  $("#updated-at").textContent = `Обновлено ${formatDate(state.analytics.generated_at, true)}`;
}

function renderAnalytics() {
  const data = state.analytics;
  if (!data) return;
  const kpis = [
    ["Активные сотрудники", data.kpis.active_employees, `${data.kpis.users_total} аккаунтов всего`, ""],
    ["Открытые задачи", data.kpis.tasks_open, `${data.kpis.tasks_done_30d} выполнено за 30 дней`, ""],
    ["Просрочено", data.kpis.tasks_overdue, "Требуют управленческого решения", "danger"],
    ["Завершённость", `${data.kpis.completion_percent}%`, `${data.kpis.projects_active} активных проектов`, "success"],
    ["Сигналы перегруза", data.kpis.overload_reports_30d, "За последние 30 дней", data.kpis.overload_reports_30d ? "danger" : "success"],
  ];
  $("#kpi-grid").innerHTML = kpis.map(([label, value, hint, tone]) => `<article class="kpi glass ${tone}"><div class="kpi-label">${esc(label)}</div><div class="kpi-value">${esc(value)}</div><div class="kpi-hint">${esc(hint)}</div></article>`).join("");
  renderBars("#status-chart", data.statuses);
  renderBars("#priority-chart", data.priorities);
  $("#employee-analytics").innerHTML = data.employees.length ? data.employees.map((item) => {
    const level = item.workload_percent > 100 ? "danger" : item.workload_percent >= 80 ? "risk" : "";
    return `<tr><td><div class="person"><strong>${esc(item.user.full_name)}</strong><span>${esc(roleLabels[item.user.role])}</span></div></td><td>${esc(item.manager_name || "Не назначен")}</td><td>${item.open_tasks}</td><td><span class="badge ${item.overdue_tasks ? "red" : "green"}">${item.overdue_tasks}</span></td><td>${item.done_30d}</td><td><div class="load"><div class="load-head"><span>${item.planned_minutes} мин</span><span>${item.workload_percent}%</span></div><div class="mini-track"><div class="mini-fill ${level}" style="width:${Math.min(item.workload_percent, 100)}%"></div></div></div></td></tr>`;
  }).join("") : `<tr><td colspan="6" class="empty">Сотрудников пока нет</td></tr>`;
  $("#recent-tasks").innerHTML = data.recent_tasks.length ? data.recent_tasks.map((task) => {
    const progress = task.progress_by_employee.length
      ? task.progress_by_employee.map((item) => `${esc(item.full_name)}: <strong>${item.count}</strong>`).join("<br>")
      : `<span class="muted">Счёт не начат</span>`;
    return `<tr><td><div class="person"><strong>${esc(task.title)}</strong><span>${esc(statusLabels[task.status])}</span></div></td><td>${esc(task.project_name)}</td><td>${esc(task.creator_name)}</td><td>${esc(task.assignee_name)}</td><td>${progress}${task.progress_by_employee.length ? `<div class="muted">Всего: ${task.total_progress}</div>` : ""}</td><td>${formatDate(task.created_at, true)}</td></tr>`;
  }).join("") : `<tr><td colspan="6" class="empty">Созданных задач пока нет</td></tr>`;
  $("#project-analytics").innerHTML = data.projects.length ? data.projects.map((item) => `<div class="health-item"><div class="health-head"><strong><i class="dot" style="background:${esc(item.color)}"></i> ${esc(item.name)}</strong><span>${item.completion_percent}%</span></div><div class="mini-track"><div class="mini-fill" style="width:${item.completion_percent}%"></div></div><div class="health-meta"><span>Всего ${item.total_tasks}</span><span>Открыто ${item.open_tasks}</span><span>Просрочено ${item.overdue_tasks}</span></div></div>`).join("") : `<div class="empty">Нет корпоративных проектов</div>`;
  $("#overload-feed").innerHTML = data.recent_overloads.length ? data.recent_overloads.map((item) => `<div class="feed-item"><strong>${esc(item.employee_name)} · ${item.workload_percent}%</strong><p>${esc(item.task_titles.join(", "))}<br>Руководитель: ${esc(item.manager_name)}</p><time>${formatDate(item.created_at, true)}</time></div>`).join("") : `<div class="empty">Сигналов перегруза нет</div>`;
}

function renderBars(selector, items) {
  const max = Math.max(...items.map((item) => item.count), 1);
  $(selector).innerHTML = items.map((item) => `<div class="bar-row"><span>${esc(item.label)}</span><div class="bar-track"><div class="bar-fill" style="width:${Math.round(item.count / max * 100)}%"></div></div><strong>${item.count}</strong></div>`).join("");
}

async function loadUsers(query = $("#user-search")?.value.trim() || "") {
  state.users = await api("/admin/users?include_inactive=true");
  renderUsers(query);
}

const rolesUrl = "/organizations/current/roles";
const financeRights = {
  view_ledger: "Весь журнал и остаток",
  post_income: "Добавление дохода",
  post_expense: "Добавление расхода",
};

async function loadJobRoles() {
  const roles = await api(rolesUrl);
  $("#roles-table").innerHTML = roles.map(role => {
    const rights = Object.entries(financeRights).filter(([key]) => role[key]).map(([, label]) => label);
    return `<tr><td>${esc(role.name)}</td><td>${rights.join(" · ") || "Без доступа к счёту"}</td></tr>`;
  }).join("");
}

async function assignJobRoles(id) {
  const user = state.users.find(person => person.id === id);
  if (!user) return;
  const url = `${rolesUrl}/members/${id}`;
  const [roles, assignment] = await Promise.all([api(rolesUrl), api(url)]);
  openModal(`Должности · ${user.full_name}`, roles.map(role =>
    `<label class="check-row wide"><input type="checkbox" name="role" value="${role.id}" ${assignment.role_ids.includes(role.id) ? "checked" : ""}> ${esc(role.name)}</label>`
  ).join(""), async form => {
    await api(url, {method:"PUT", body:JSON.stringify({role_ids:new FormData(form).getAll("role").map(Number)})});
    closeModal(); toast("Должности сохранены");
  });
}

$("#add-role").addEventListener("click", () => {
  openModal("Новая должность", `<label class="wide">Название<input name="name" maxlength="80" minlength="2" required></label>` +
    Object.entries(financeRights).map(([key, label]) =>
      `<label class="check-row wide"><input type="checkbox" name="${key}"> ${label}</label>`
    ).join(""), async form => {
      const data = new FormData(form);
      const role = {name:data.get("name")};
      for (const key of Object.keys(financeRights)) role[key] = data.has(key);
      await api(rolesUrl, {method:"POST", body:JSON.stringify(role)});
      closeModal(); await loadJobRoles(); toast("Должность добавлена");
    });
});

function managerName(id) {
  return state.users.find((user) => user.id === id)?.full_name || "—";
}

function renderUsers(query = "") {
  const normalized = query.toLocaleLowerCase("ru-RU");
  const visibleUsers = state.users.filter((user) => !normalized || `${user.full_name} ${user.email}`.toLocaleLowerCase("ru-RU").includes(normalized));
  $("#users-table").innerHTML = visibleUsers.length ? visibleUsers.map((user) => `<tr><td><div class="person"><strong>${esc(user.full_name)}</strong><span>${esc(user.email)}</span></div></td><td><span class="badge">${esc(roleLabels[user.role])}</span></td><td>${esc(managerName(user.manager_id))}</td><td>${user.open_tasks} / ${user.total_tasks}</td><td><span class="badge ${user.overdue_tasks ? "red" : "green"}">${user.overdue_tasks}</span></td><td><span class="badge ${user.is_active ? "green" : "gray"}">${user.is_active ? "Активен" : "Отключён"}</span></td><td><div class="row-actions">${user.organization_id && user.organization_id === state.me.organization?.id && user.role !== "personal" ? `<button data-action="staff-roles" data-id="${user.id}">Должности</button>` : ""}<button data-action="edit-user" data-id="${user.id}">Изменить</button>${user.id !== state.me.id && user.is_active ? `<button data-action="delete-user" data-id="${user.id}">Отключить</button>` : ""}</div></td></tr>`).join("") : `<tr><td colspan="7" class="empty">Пользователи не найдены</td></tr>`;
}

async function loadProjects() {
  if (!state.me?.is_superadmin) return;
  if (!state.me?.is_superadmin) return;
  const activeOnly = $("#projects-active-only")?.checked;
  state.projects = await api(`/admin/projects?include_archived=${activeOnly ? "false" : "true"}`);
  renderProjects();
}

function renderProjects() {
  $("#projects-grid").innerHTML = state.projects.length ? state.projects.map((project) => `<article class="project-card glass"><div class="project-top"><div style="display:flex;gap:9px"><i class="project-color" style="background:${esc(project.color)}"></i><div><h3>${esc(project.name)}</h3><span class="badge ${project.is_archived ? "gray" : "green"}">${project.is_archived ? "Архив" : "Активен"}</span></div></div><div class="row-actions"><button data-action="edit-project" data-id="${project.id}">Изменить</button></div></div><p>${esc(project.description || "Без описания")}</p><div class="project-stats"><div class="project-stat"><strong>${project.total_tasks}</strong><span>задач</span></div><div class="project-stat"><strong>${project.overdue_tasks}</strong><span>просрочено</span></div><div class="project-stat"><strong>${project.completion_percent}%</strong><span>готово</span></div></div><div class="health-meta"><span>Владелец: ${esc(project.owner_name)}</span><span>Участников: ${project.member_ids.length}</span></div>${!project.is_archived ? `<button class="button button-ghost" data-action="delete-project" data-id="${project.id}" style="width:100%;margin-top:12px">Архивировать</button>` : ""}</article>`).join("") : `<article class="panel glass empty">Проекты не найдены</article>`;
}

async function loadTasks() {
  const query = $("#task-search").value.trim();
  const status = $("#task-status-filter").value;
  state.tasks = await api(`/admin/tasks?limit=500${query ? `&query=${encodeURIComponent(query)}` : ""}${status ? `&status=${encodeURIComponent(status)}` : ""}`);
  if ($("#hide-closed-tasks")?.checked) state.tasks = state.tasks.filter((task) => !["done", "cancelled"].includes(task.status));
  renderTasks();
}

function renderTasks() {
  $("#tasks-table").innerHTML = state.tasks.length ? state.tasks.map((task) => `<tr><td><div class="person"><strong>${esc(task.title)}</strong><span>${esc(task.tags.map((tag) => `#${tag}`).join(" ") || "Без тегов")}</span></div></td><td>${esc(task.project_name)}</td><td>${esc(task.primary_assignee.full_name)}</td><td><span class="badge ${task.status === "done" ? "green" : task.status === "cancelled" ? "gray" : task.status === "waiting" ? "amber" : ""}">${esc(statusLabels[task.status])}</span></td><td><span class="badge ${task.priority === "critical" ? "red" : task.priority === "high" ? "amber" : "gray"}">${esc(priorityLabels[task.priority])}</span></td><td>${formatDate(task.due_at)}</td><td><div class="row-actions"><button data-action="edit-task" data-id="${task.id}">Изменить</button>${task.status !== "cancelled" ? `<button data-action="delete-task" data-id="${task.id}">Отменить</button>` : ""}</div></td></tr>`).join("") : `<tr><td colspan="7" class="empty">Задачи не найдены</td></tr>`;
}

async function loadIntegrationKeys() {
  state.integrationKeys = await api("/integrations/keys");
  $("#integration-keys-table").innerHTML = state.integrationKeys.length
    ? state.integrationKeys.map((key) => `<tr><td><strong>${esc(key.name)}</strong></td><td><code>${esc(key.key_prefix)}…</code></td><td>${formatDate(key.created_at, true)}</td><td>${formatDate(key.last_used_at, true)}</td><td><span class="badge ${key.is_active ? "green" : "gray"}">${key.is_active ? "Активен" : "Отозван"}</span></td><td><div class="row-actions">${key.is_active ? `<button data-action="revoke-integration-key" data-id="${key.id}">Отозвать</button>` : ""}</div></td></tr>`).join("")
    : `<tr><td colspan="6" class="empty">Интеграционных ключей пока нет</td></tr>`;
}

function integrationKeyModal() {
  openModal("Новый интеграционный ключ", `
    <label class="wide">Название<input name="name" placeholder="Например, Telegram-бот" required minlength="2" maxlength="120"></label>
    <p class="muted wide">Секрет будет показан только один раз. Сохраните его в защищённом хранилище сервиса.</p>
  `, async (form) => {
    const created = await api("/integrations/keys", { method: "POST", body: JSON.stringify({ name: new FormData(form).get("name") }) });
    closeModal();
    await loadIntegrationKeys();
    openModal("Ключ создан", `
      <label class="wide">Секретный ключ<input id="created-api-key" value="${esc(created.api_key)}" readonly></label>
      <p class="muted wide">Скопируйте ключ сейчас: после закрытия окна восстановить его нельзя.</p>
    `, async () => {
      await navigator.clipboard.writeText(created.api_key);
      closeModal();
      toast("Ключ скопирован");
    }, "Скопировать и закрыть");
  }, "Создать ключ");
}

function openModal(title, body, onSubmit, submitLabel = "Сохранить") {
  $("#modal-title").textContent = title;
  $("#modal-body").innerHTML = body;
  $("#modal-error").hidden = true;
  $("#modal-submit").textContent = submitLabel;
  state.modalSubmit = onSubmit;
  $("#modal").hidden = false;
  $("#modal-body input, #modal-body select")?.focus();
}

function closeModal() {
  $("#modal").hidden = true;
  state.modalSubmit = null;
}

function managersOptions(selected) {
  return `<option value="">Не назначен</option>${state.users.filter((user) => user.is_active && ["leader", "admin", "chief_manager"].includes(user.role)).map((user) => `<option value="${user.id}" ${user.id === selected ? "selected" : ""}>${esc(user.full_name)}</option>`).join("")}`;
}

function corporateUserOptions(selected) {
  return state.users.filter((user) => user.is_active && user.role !== "personal").map((user) => `<option value="${user.id}" ${user.id === selected ? "selected" : ""}>${esc(user.full_name)} · ${esc(roleLabels[user.role])}</option>`).join("");
}

function userModal(user = null) {
  const editingPersonal = user?.role === "personal";
  openModal(user ? "Изменить пользователя" : "Новый пользователь", `
    <label>Имя<input name="full_name" value="${esc(user?.full_name || "")}" required minlength="2"></label>
    <label>Email<input name="email" type="email" value="${esc(user?.email || "")}" required></label>
    <label>Роль<select name="role" ${editingPersonal ? "disabled" : ""}>${editingPersonal ? `<option value="personal" selected>Личный аккаунт</option>` : `<option value="manager" ${!user || user.role === "manager" ? "selected" : ""}>Сотрудник</option><option value="chief_manager" ${user?.role === "chief_manager" ? "selected" : ""}>Главный менеджер</option><option value="admin" ${user?.role === "admin" ? "selected" : ""}>Администратор</option>${state.me.role === "leader" || state.me.is_superadmin ? `<option value="leader" ${user?.role === "leader" ? "selected" : ""}>Руководитель</option>` : ""}`}</select></label>
    ${editingPersonal ? "" : `<label>Руководитель<select name="manager_id">${managersOptions(user?.manager_id || (!user ? state.me.id : null))}</select></label>`}
    ${!user && state.me.is_superadmin && (state.orgs || []).length ? `<label>Компания<select name="organization_id">${state.orgs.map((org) => `<option value="${org.id}">${esc(org.name)}</option>`).join("")}</select></label>` : ""}
    <label>Рабочий день, минут<input name="workday_minutes" type="number" min="60" max="960" value="${user?.workday_minutes || 480}" required></label>
    <label>${user ? "Новый пароль (необязательно)" : "Временный пароль"}<input name="password" type="password" ${user ? "" : "required"} minlength="8"></label>
    ${user ? `<label class="check-row wide"><input name="is_active" type="checkbox" ${user.is_active ? "checked" : ""}> Аккаунт активен</label>` : ""}
  `, async (form) => {
    const data = Object.fromEntries(new FormData(form));
    const payload = {
      full_name: data.full_name,
      ...(!user || data.email !== user.email ? { email: data.email } : {}),
      ...(editingPersonal ? {} : {
        ...(!user || data.role !== user.role ? { role: data.role } : {}),
        manager_id: data.manager_id ? Number(data.manager_id) : null,
      }),
      workday_minutes: Number(data.workday_minutes),
      ...(data.password ? { password: data.password } : {}),
      ...(user ? { is_active: form.elements.is_active.checked } : {}),
      ...(!user && data.organization_id ? { organization_id: Number(data.organization_id) } : {}),
    };
    await api(user ? `/admin/users/${user.id}` : "/admin/users", { method: user ? "PATCH" : "POST", body: JSON.stringify(payload) });
    closeModal(); await loadUsers(); await loadAnalytics(); toast(user ? "Пользователь обновлён" : "Пользователь создан");
  }, user ? "Сохранить" : "Создать");
}

function projectModal(project = null) {
  const corporate = state.users.filter((user) => user.is_active && user.role !== "personal");
  openModal(project ? "Изменить проект" : "Новый проект", `
    <label class="wide">Название<input name="name" value="${esc(project?.name || "")}" required minlength="2"></label>
    <label class="wide">Описание<textarea name="description">${esc(project?.description || "")}</textarea></label>
    <label>Владелец<select name="owner_id" required>${corporateUserOptions(project?.owner_id || state.me.id)}</select></label>
    <label>Цвет<input name="color" type="color" value="${esc(project?.color || "#2F7D5B")}"></label>
    <div class="wide"><label>Участники</label><div class="checkboxes">${corporate.map((user) => `<label><input type="checkbox" name="member_ids" value="${user.id}" ${project?.member_ids.includes(user.id) || (!project && user.id === state.me.id) ? "checked" : ""}>${esc(user.full_name)}</label>`).join("")}</div></div>
    ${project ? `<label class="check-row wide"><input name="is_archived" type="checkbox" ${project.is_archived ? "checked" : ""}> Проект в архиве</label>` : ""}
  `, async (form) => {
    const data = new FormData(form);
    const payload = { name: data.get("name"), description: data.get("description"), owner_id: Number(data.get("owner_id")), color: data.get("color"), member_ids: data.getAll("member_ids").map(Number), ...(project ? { is_archived: form.elements.is_archived.checked } : {}) };
    await api(project ? `/admin/projects/${project.id}` : "/admin/projects", { method: project ? "PATCH" : "POST", body: JSON.stringify(payload) });
    closeModal(); await loadProjects(); await loadAnalytics(); toast(project ? "Проект обновлён" : "Проект создан");
  }, project ? "Сохранить" : "Создать");
}

function taskModal(task = null) {
  const activeProjects = state.projects.filter((project) => !project.is_archived || project.id === task?.project_id);
  openModal(task ? "Изменить задачу" : "Новая задача", `
    <label class="wide">Название<input name="title" value="${esc(task?.title || "")}" required minlength="2"></label>
    <label class="wide">Описание<textarea name="description">${esc(task?.description || "")}</textarea></label>
    <label>Проект<select name="project_id" required ${task ? "disabled" : ""}>${activeProjects.map((project) => `<option value="${project.id}" ${project.id === task?.project_id ? "selected" : ""}>${esc(project.name)}</option>`).join("")}</select></label>
    <label>Ответственный<select name="primary_assignee_id" required>${corporateUserOptions(task?.primary_assignee.id || state.me.id)}</select></label>
    <label>Статус<select name="status">${Object.entries(statusLabels).map(([value,label]) => `<option value="${value}" ${value === (task?.status || "new") ? "selected" : ""}>${label}</option>`).join("")}</select></label>
    <label>Приоритет<select name="priority">${Object.entries(priorityLabels).map(([value,label]) => `<option value="${value}" ${value === (task?.priority || "medium") ? "selected" : ""}>${label}</option>`).join("")}</select></label>
    <label>Срок<input name="due_at" type="datetime-local" value="${toInputDate(task?.due_at)}"></label>
    <label>Оценка, минут<input name="estimate_minutes" type="number" min="5" max="1440" value="${task?.estimate_minutes || ""}"></label>
    <label class="wide">Теги<input name="tags" value="${esc(task?.tags.map((tag) => `#${tag}`).join(" ") || "")}" placeholder="#отчет #важное"></label>
    <label class="wide">Причина ожидания<textarea name="waiting_reason">${esc(task?.waiting_reason || "")}</textarea></label>
  `, async (form) => {
    const data = Object.fromEntries(new FormData(form));
    const payload = { title: data.title, description: data.description, primary_assignee_id: Number(data.primary_assignee_id), status: data.status, priority: data.priority, due_at: data.due_at ? new Date(data.due_at).toISOString() : null, estimate_minutes: data.estimate_minutes ? Number(data.estimate_minutes) : null, waiting_reason: data.waiting_reason || null, tags: data.tags.split(/[\s,#]+/).filter(Boolean), ...(task ? {} : { project_id: Number(form.elements.project_id.value), collaborator_ids: [] }) };
    await api(task ? `/admin/tasks/${task.id}` : "/admin/tasks", { method: task ? "PATCH" : "POST", body: JSON.stringify(payload) });
    closeModal(); await loadTasks(); await loadAnalytics(); toast(task ? "Задача обновлена" : "Задача создана");
  }, task ? "Сохранить" : "Создать");
}

function passwordModal() {
  openModal("Смена пароля", `
    <label class="wide">Текущий пароль<input name="current_password" type="password" autocomplete="current-password" required minlength="8"></label>
    <label class="wide">Новый пароль<input name="new_password" type="password" autocomplete="new-password" required minlength="8"></label>
    <p class="muted wide">После смены пароля все прежние сессии будут завершены.</p>
  `, async (form) => {
    const data = Object.fromEntries(new FormData(form));
    const response = await api("/auth/change-password", {
      method: "POST",
      body: JSON.stringify(data),
    });
    state.token = response.access_token;
    state.me = response.user;
    localStorage.setItem("elite-admin-token", state.token);
    closeModal();
    toast("Пароль изменён");
  }, "Сменить пароль");
}

async function confirmAction(message, action, success) {
  if (!window.confirm(message)) return;
  try { await action(); toast(success); } catch (error) { toast(error.message, true); }
}

document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  const id = Number(button.dataset.id);
  const action = button.dataset.action;
  if (action === "activate") {
    const order = state.testers.find(item => item.id === id);
    openModal("Подключить " + order.company, `
      <label>Номер подписанного договора<input name="contract" maxlength="120" required></label>
      <label>Почта администратора<input type="email" name="admin_email" value="${esc(order.email)}" required></label>
      <label>Временный пароль для передачи агентом<input type="password" minlength="12" maxlength="128" name="password" required autocomplete="new-password"></label>
      <label><input type="checkbox" required> Агент подтвердил договор и оплату</label>`, async form => {
        await api(`/admin/purchases/${id}/activate`, {method:"POST", body:JSON.stringify(Object.fromEntries(new FormData(form)))});
        closeModal(); await loadTesters(); await loadUsers(); state.orgs = await api("/organizations");
        toast("Компания подключена. Передайте администратору логин и временный пароль.");
      }, "Активировать доступ");
  }
  if (action === "staff-roles") void assignJobRoles(id).catch(error => toast(error.message, true));
  if (action === "edit-user") userModal(state.users.find((item) => item.id === id));
  if (action === "delete-user") void confirmAction("Отключить пользователя и завершить его активные сессии?", async () => { await api(`/admin/users/${id}`, { method: "DELETE" }); await loadUsers(); await loadAnalytics(); }, "Пользователь отключён");
  if (action === "edit-project") projectModal(state.projects.find((item) => item.id === id));
  if (action === "delete-project") void confirmAction("Архивировать проект? Он станет доступен только для чтения.", async () => { await api(`/admin/projects/${id}`, { method: "DELETE" }); await loadProjects(); await loadAnalytics(); }, "Проект архивирован");
  if (action === "edit-task") taskModal(state.tasks.find((item) => item.id === id));
  if (action === "delete-task") void confirmAction("Отменить задачу? История сохранится.", async () => { await api(`/admin/tasks/${id}`, { method: "DELETE" }); await loadTasks(); await loadAnalytics(); }, "Задача отменена");
  if (action === "revoke-integration-key") void confirmAction("Отозвать ключ? Подключённые к нему сервисы сразу потеряют доступ.", async () => { await api(`/integrations/keys/${id}`, { method: "DELETE" }); await loadIntegrationKeys(); }, "Интеграционный ключ отозван");
  if (action === "edit-org") orgModal((state.orgs || []).find((item) => item.id === id));
  if (action === "delete-tester") void confirmAction("Удалить заявку тестировщика?", async () => { await api(`/admin/tester-applications/${id}`, { method: "DELETE" }); await loadTesters(); }, "Заявка удалена");
});

document.addEventListener("change", (event) => {
  const select = event.target.closest('[data-action="tester-status"]');
  if (!select) return;
  void api(`/admin/tester-applications/${select.dataset.id}`, { method: "PATCH", body: JSON.stringify({ status: select.value }) })
    .then(() => toast("Статус заявки обновлён"))
    .catch((error) => { toast(error.message, true); void loadTesters(); });
});

$("#login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const error = $("#login-error");
  const submit = event.currentTarget.querySelector("button[type=submit]");
  error.hidden = true; submit.disabled = true;
  try { await authenticate($("#login-email").value, $("#login-password").value); await startApp(); }
  catch (caught) { error.textContent = caught.message; error.hidden = false; logout(false); }
  finally { submit.disabled = false; }
});

$$('.nav-item').forEach((button) => button.addEventListener("click", () => setView(button.dataset.view)));
$("#logout-button").addEventListener("click", () => logout());
$("#change-password-button").addEventListener("click", passwordModal);
$("#refresh-button").addEventListener("click", async () => { try { await Promise.all([loadUsers(), loadProjects(), loadAnalytics(), ...(state.view === "tasks" ? [loadTasks()] : []), ...(state.view === "integrations" ? [loadIntegrationKeys()] : []), ...(state.view === "notifications" ? [loadNotifications()] : []), ...(state.view === "testers" ? [loadTesters()] : [])]); toast("Данные обновлены"); } catch (error) { toast(error.message, true); } });
$("#refresh-testers").addEventListener("click", () => void loadTesters());
$("#refresh-deliveries").addEventListener("click", () => void loadNotifications());
$("#add-user").addEventListener("click", () => userModal());
$("#add-project").addEventListener("click", () => projectModal());
$("#add-task").addEventListener("click", () => taskModal());
$("#add-integration-key").addEventListener("click", integrationKeyModal);
$("#add-org").addEventListener("click", () => orgModal());
$("#projects-active-only").addEventListener("change", () => void loadProjects());
$("#task-status-filter").addEventListener("change", () => void loadTasks());
$("#hide-closed-tasks").addEventListener("change", () => void loadTasks());
$("#modal-close").addEventListener("click", closeModal);
$("#modal-cancel").addEventListener("click", closeModal);
$("#modal").addEventListener("click", (event) => { if (event.target === event.currentTarget) closeModal(); });
$("#modal-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!state.modalSubmit) return;
  const submit = $("#modal-submit");
  const error = $("#modal-error");
  submit.disabled = true; error.hidden = true;
  try { await state.modalSubmit(event.currentTarget); }
  catch (caught) { error.textContent = caught.message; error.hidden = false; }
  finally { submit.disabled = false; }
});

let userSearchTimer;
$("#user-search").addEventListener("input", (event) => { clearTimeout(userSearchTimer); userSearchTimer = setTimeout(() => void loadUsers(event.target.value), 250); });
let taskSearchTimer;
$("#task-search").addEventListener("input", () => { clearTimeout(taskSearchTimer); taskSearchTimer = setTimeout(() => void loadTasks(), 250); });

if (state.token) {
  startApp().catch((error) => { logout(false); $("#login-error").textContent = error.message; $("#login-error").hidden = false; });
}
