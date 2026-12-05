import { useCallback, useEffect, useRef, useState } from "react";
import { FlatList, RefreshControl, ScrollView, StyleSheet, View } from "react-native";

import { api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import type { TabKey } from "../components/BottomBar";
import { MotivatorCat, TASK_CAT_PHRASES } from "../components/CatMascot";
import { MenuButton } from "../components/drawer";
import { TaskFolders } from "../components/TaskFolders";
import { TaskCard } from "../components/TaskCard";
import { useCompanyFinance } from "../components/CompanyFinance";
import { TaskFormModal } from "../components/TaskFormModal";
import { LocalTaskModal } from "../components/LocalTaskModal";
import { Chip, EmptyState, ErrorState, IconButton, LoadingState, PageHeader, PrimaryButton, Screen, type IconName } from "../components/ui";
import { todayKey } from "../lib/dates";
import { getLocalTasks, type LocalTask } from "../lib/localTasks";
import { syncLocalTasks } from "../lib/syncLocalTasks";
import { useLayout } from "../lib/layout";
import { spacing, useStyles } from "../theme";
import { isCompanyManager, type TaskListItem, type TaskFolder } from "../types";

type TaskView = "all" | "today" | "week" | "overdue" | "favorites" | "done" | "hidden";

const filters: ReadonlyArray<{ key: TaskView; label: string; icon: IconName; empty: string }> = [
  { key: "all", label: "Все", icon: "list", empty: "Активных задач нет — можно выдохнуть." },
  { key: "today", label: "Сегодня", icon: "sun", empty: "На сегодня сроков нет." },
  { key: "week", label: "Неделя", icon: "calendar", empty: "На этой неделе сроков нет." },
  { key: "overdue", label: "Просрочено", icon: "alert-circle", empty: "Просроченных задач нет." },
  { key: "favorites", label: "Избранное", icon: "star", empty: "Отметьте задачу звёздочкой, чтобы она появилась здесь." },
  { key: "done", label: "Завершённые", icon: "check-circle", empty: "Завершённых задач пока нет." },
  { key: "hidden", label: "Скрытые", icon: "eye-off", empty: "Скрытых задач нет — всё на виду." },
];

export function TasksScreen({
  openTask,
  onNavigate,
  liveVersion,
}: {
  openTask: (taskId: number) => void;
  onNavigate: (tab: TabKey) => void;
  liveVersion: number;
}) {
  const { token, user } = useAuth();
  const styles = useStyles(makeStyles);
  const { gutter, isWide } = useLayout();
  const [view, setView] = useState<TaskView>("all");
  const [folder, setFolder] = useState("all");
  const [folders, setFolders] = useState<TaskFolder[]>([]);
  const [movingTask, setMovingTask] = useState<TaskListItem | null>(null);
  const [sort, setSort] = useState("urgency");
  const [items, setItems] = useState<TaskListItem[]>([]);
  const [localItems, setLocalItems] = useState<LocalTask[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const finance = useCompanyFinance(refreshing);
  const [creating, setCreating] = useState(false);
  const [localCreating, setLocalCreating] = useState(false);
  const [editingLocal, setEditingLocal] = useState<LocalTask | null>(null);

  const requestVersion = useRef(0);
  const load = useCallback(async () => {
    if (!token) return;
    const request = ++requestVersion.current;
    setError("");
    try {
      // Появилась сеть — переносим локальные задачи на сервер, нет — остаются на устройстве.
      if (user) await syncLocalTasks(token, user.id);
      const [server, local, folderList] = await Promise.all([
        api.tasks(token, view, sort, folder),
        user ? getLocalTasks(user.id) : Promise.resolve([]),
        api.folders(token),
      ]);
      if (request !== requestVersion.current) return;
      const now = Date.now();
      const today = todayKey();
      const weekEnd = now + 7 * 86400000;
      setItems(server);
      setFolders(folderList);
      setLocalItems(local.filter((task) => {
        if (folder !== "all" && folder !== "unfiled") return false;
        const due = task.dueAt ? new Date(task.dueAt).getTime() : null;
        if (view === "today") return task.dueAt?.slice(0, 10) === today;
        if (view === "week") return due !== null && due >= now && due < weekEnd;
        if (view === "overdue") return due !== null && due < now && task.status !== "done";
        if (view === "done") return task.status === "done";
        if (view === "favorites" || view === "hidden") return false;
        return task.status !== "done";
      }));
    } catch (caught) {
      if (request !== requestVersion.current) return;
      setError(caught instanceof Error ? caught.message : "Ошибка загрузки");
    } finally {
      if (request === requestVersion.current) {
        setLoading(false);
        setRefreshing(false);
      }
    }
  }, [token, user, view, sort, folder]);

  useEffect(() => {
    setLoading(true);
    void load();
  }, [load]);

  // Событие из WebSocket (назначение, смена статуса) — тихо перезагружаем список.
  useEffect(() => {
    if (liveVersion > 0) void load();
  }, [liveVersion, load]);

  const active = filters.find((item) => item.key === view) ?? filters[0];
  const columns = isWide ? 2 : 1;

  const taskActions = (
<View style={styles.actions}>
            {/* На телефоне вкладки поиска в нижней панели нет — открываем его отсюда. */}
            {!isWide ? <IconButton icon="search" label="Поиск" onPress={() => onNavigate("search")} /> : null}
            <PrimaryButton compact icon="plus" title={isCompanyManager(user?.role) ? "Рабочая" : "Личная"} onPress={() => isCompanyManager(user?.role) ? setCreating(true) : setLocalCreating(true)} />
            {isCompanyManager(user?.role) ? <IconButton icon="user" label="Личная задача" onPress={() => setLocalCreating(true)} /> : null}
          </View>
  );

  return (
    <Screen>
      <PageHeader
        title="Мои задачи"
        eyebrow="Единый список"
        leading={!isWide ? <MenuButton /> : undefined}
        action={isWide ? taskActions : undefined}
      />
      {!isWide ? <View style={{ paddingHorizontal: gutter, alignItems: "flex-end", marginBottom: 12 }}>{taskActions}</View> : null}
      {finance.available ? <View style={{paddingHorizontal:gutter, marginBottom:12, flexDirection:"row", flexWrap:"wrap", gap:8}}>
        <PrimaryButton compact tone="strong" icon="book-open" title={finance.rights.view_ledger ? "Общий счёт" : "Мои операции"} onPress={() => finance.open("journal")} />
        {finance.rights.post_income ? <PrimaryButton compact icon="arrow-down-left" title="Добавить доход" onPress={() => finance.open("income")} /> : null}
        {finance.rights.post_expense ? <PrimaryButton compact icon="arrow-up-right" title="Добавить расход" onPress={() => finance.open("expense")} /> : null}
      </View> : null}
      {finance.modal}
      {token ? <TaskFolders token={token} folders={folders} selected={folder} onSelect={setFolder} onChanged={() => void load()} movingTask={movingTask} onMoveClose={() => setMovingTask(null)} /> : null}
      <View style={styles.filterContainer}>
        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={[styles.filters, { paddingHorizontal: gutter }]}
        >
          {filters.map((filter) => (
            <Chip key={filter.key} icon={filter.icon} label={filter.label} active={view === filter.key} onPress={() => setView(filter.key)} />
          ))}
        </ScrollView>
      </View>
      <View style={[styles.actions, { paddingHorizontal: gutter, marginBottom: 12, flexWrap: "wrap" }]}>
        {[["urgency", "Срочность"], ["created", "Дата создания"], ["deadline", "Срок"]].map(([key, label]) => (
          <Chip key={key} label={label!} active={sort === key} onPress={() => setSort(key!)} />
        ))}
      </View>
      {loading ? (
        <LoadingState />
      ) : error ? (
        <ErrorState message={error} retry={() => void load()} />
      ) : (
        <FlatList
          key={`columns-${columns}`}
          data={[
            ...localItems.map((task) => ({ kind: "local" as const, task })),
            ...items.map((task) => ({ kind: "server" as const, task })),
          ].sort((a, b) => {
            const dueA = (a.kind === "local" ? a.task.dueAt : a.task.due_at);
            const dueB = (b.kind === "local" ? b.task.dueAt : b.task.due_at);
            const createdA = a.kind === "local" ? a.task.createdAt : a.task.created_at;
            const createdB = b.kind === "local" ? b.task.createdAt : b.task.created_at;
            if (sort === "created") return Date.parse(createdB) - Date.parse(createdA);
            if (sort === "urgency") {
              const rank = { critical: 0, high: 1, medium: 2, low: 3 };
              const priority = rank[a.task.priority] - rank[b.task.priority];
              if (priority) return priority;
            }
            if (!dueA && dueB) return 1;
            if (dueA && !dueB) return -1;
            return (dueA && dueB ? Date.parse(dueA) - Date.parse(dueB) : 0) || Date.parse(createdB) - Date.parse(createdA);
          })}
          numColumns={columns}
          keyExtractor={(item) => `${item.kind}:${item.task.id}`}
          // Кот появляется только когда список не пуст — иначе их было бы два.
          ListHeaderComponent={
            user?.show_cat_mascot && items.length + localItems.length > 0 ? (
              <View style={[styles.catRow, { paddingHorizontal: gutter }]}>
                <MotivatorCat phrases={TASK_CAT_PHRASES} variant="moving" size={52} />
              </View>
            ) : undefined
          }
          renderItem={({ item }) => (
            <View style={columns > 1 ? styles.halfColumn : undefined}>
              {item.kind === "server" ? <View style={{ paddingHorizontal: gutter, marginBottom: 6, alignItems: "flex-start" }}>
                <Chip icon="folder" label={folders.find(f => f.id === item.task.folder_id)?.name ?? "В папку"} active={false} onPress={() => setMovingTask(item.task)} />
              </View> : null}
              {item.kind === "server" ? <TaskCard task={item.task} onPress={() => openTask(item.task.id)} /> : <TaskCard task={{
                id: -1, project_id: -1, project_name: "Локально · только вам", title: item.task.title,
                status: item.task.status, priority: item.task.priority, due_at: item.task.dueAt,
                primary_assignee: { id: user?.id ?? 0, full_name: user?.full_name ?? "Вы", role: user?.role ?? "manager" },
                is_favorite: false, is_hidden: false, estimate_minutes: item.task.estimateMinutes,
                completed_at: item.task.status === "done" ? item.task.updatedAt : null,
                created_at: item.task.createdAt, updated_at: item.task.updatedAt, tags: ["локально"],
              }} onPress={() => setEditingLocal(item.task)} />}
            </View>
          )}
          contentContainerStyle={items.length || localItems.length ? styles.list : styles.emptyList}
          refreshControl={
            <RefreshControl
              refreshing={refreshing}
              onRefresh={() => {
                setRefreshing(true);
                void load();
              }}
            />
          }
          ListEmptyComponent={
            <View style={styles.emptyWrap}>
              {user?.show_cat_mascot ? <MotivatorCat phrases={TASK_CAT_PHRASES} variant="empty" size={72} /> : null}
              <EmptyState icon={active?.icon ?? "check"} title="Задач нет" text={active?.empty ?? ""} />
            </View>
          }
        />
      )}
      <TaskFormModal
        visible={creating}
        initialDay={view === "today" ? todayKey() : undefined}
        onClose={() => setCreating(false)}
        onCreated={() => {
          setCreating(false);
          void load();
        }}
      />
      <LocalTaskModal visible={localCreating || editingLocal !== null} task={editingLocal} initialDay={view === "today" ? todayKey() : undefined} onClose={() => { setLocalCreating(false); setEditingLocal(null); }} onSaved={() => { setLocalCreating(false); setEditingLocal(null); void load(); }} />
    </Screen>
  );
}

const makeStyles = () =>
  StyleSheet.create({
    actions: { flexDirection: "row", alignItems: "center", gap: 8 },
    filterContainer: { flexGrow: 0, marginBottom: spacing.sm },
    filters: { gap: spacing.sm, paddingBottom: spacing.sm },
    halfColumn: { width: "50%" },
    catRow: { marginBottom: spacing.sm },
    emptyWrap: { alignItems: "center", gap: spacing.sm },
    list: { paddingBottom: 120 },
    emptyList: { flexGrow: 1, justifyContent: "center", paddingBottom: 120 },
  });
