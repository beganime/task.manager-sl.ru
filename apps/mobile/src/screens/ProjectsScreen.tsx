import { Feather } from "@expo/vector-icons";
import { useCallback, useEffect, useState } from "react";
import { Pressable, RefreshControl, StyleSheet, Text, View } from "react-native";

import { api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { MenuButton } from "../components/drawer";
import { DayPicker, FieldLabel, PriorityPicker } from "../components/formParts";
import { ProjectChat } from "../components/ProjectChat";
import { TaskCard } from "../components/TaskCard";
import { TaskFormModal } from "../components/TaskFormModal";
import {
  Avatar,
  Chip,
  EmptyState,
  ErrorState,
  ErrorText,
  Field,
  GlassCard,
  IconButton,
  LoadingState,
  ModalScreen,
  PageHeader,
  PrimaryButton,
  Screen,
  ScreenScroll,
  SecondaryButton,
  SectionHeader,
  Segmented,
} from "../components/ui";
import { dayToDueIso, isValidDayKey, plural } from "../lib/dates";
import { useBackHandler } from "../lib/hardwareBack";
import { confirmAction, useLayout } from "../lib/layout";
import { fonts, radius, spacing, useStyles, useTheme, type Palette } from "../theme";
import { isCompanyManager, roleLabels, type Me, type Project, type RecurringTemplate, type TaskListItem, type TaskPriority, type User } from "../types";

const projectColors = ["#F07A2B", "#2F7D5B", "#4570B8", "#8A5CC7", "#D4554F", "#B97A12"] as const;

/**
 * Право управлять проектом (участники, архив) окончательно проверяет сервер;
 * здесь только прячем кнопки, которые всё равно вернули бы 403.
 */
function canManageProject(project: Project, user: Me | null): boolean {
  if (!user) return false;
  return isCompanyManager(user.role);
}

function membersLabel(count: number): string {
  return `${count} ${plural(count, ["участник", "участника", "участников"])}`;
}

export function ProjectsScreen({
  openTask,
  onImmersiveChange,
  liveVersion = 0,
}: {
  openTask: (taskId: number) => void;
  /** Чат проекта занимает весь экран: приложению нужно спрятать нижнюю навигацию. */
  onImmersiveChange?: (immersive: boolean) => void;
  /** Счётчик live-событий: перезагружаем список при изменениях с других устройств. */
  liveVersion?: number;
}) {
  const { token, user } = useAuth();
  const { isWide } = useLayout();
  const [projects, setProjects] = useState<Project[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [creating, setCreating] = useState(false);

  const loadProjects = useCallback(async () => {
    if (!token) return;
    setError("");
    try {
      setProjects(await api.projects(token));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Ошибка загрузки");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [token]);

  useEffect(() => {
    void loadProjects();
  }, [loadProjects]);

  // Задачи/проекты изменились на другом устройстве — подтягиваем свежие данные.
  useEffect(() => {
    if (liveVersion > 0) void loadProjects();
  }, [liveVersion, loadProjects]);

  const selected = projects.find((project) => project.id === selectedId) ?? null;

  // Аппаратная «назад»: из карточки проекта возвращаемся к списку.
  useBackHandler(
    useCallback(() => {
      if (selectedId !== null) {
        setSelectedId(null);
        return true;
      }
      return false;
    }, [selectedId]),
  );

  if (selected) {
    return (
      <ProjectDetail
        project={selected}
        allProjects={projects}
        openTask={openTask}
        onBack={() => setSelectedId(null)}
        onChanged={(updated) => setProjects((current) => current.map((item) => (item.id === updated.id ? updated : item)))}
        onCreated={(created) => setProjects((current) => [...current, created])}
        onArchived={() => {
          setSelectedId(null);
          void loadProjects();
        }}
        onOpenProject={setSelectedId}
        onImmersiveChange={onImmersiveChange}
      />
    );
  }

  // Дерево: корневые проекты в своих группах, подпроекты — внутри карточки родителя.
  const roots = projects.filter((project) => !project.parent_id);
  const personal = roots.filter((project) => project.is_personal);
  const corporate = roots.filter((project) => !project.is_personal);

  return (
    <Screen>
      <PageHeader
        eyebrow="Рабочие пространства"
        title="Проекты"
        leading={!isWide ? <MenuButton /> : undefined}
        action={<PrimaryButton compact icon="plus" title="Проект" onPress={() => setCreating(true)} />}
      />
      {loading ? (
        <LoadingState />
      ) : error ? (
        <ErrorState message={error} retry={() => void loadProjects()} />
      ) : (
        <ScreenScroll
          refreshControl={
            <RefreshControl
              refreshing={refreshing}
              onRefresh={() => {
                setRefreshing(true);
                void loadProjects();
              }}
            />
          }
        >
          {!projects.length ? (
            <EmptyState icon="grid" title="Проектов нет" text="Создайте личный проект — например, «Дом» или «Учёба»." />
          ) : null}
          {personal.length ? <ProjectGroup title="Личные" projects={personal} all={projects} onOpen={setSelectedId} /> : null}
          {corporate.length ? <ProjectGroup title="Компания" projects={corporate} all={projects} onOpen={setSelectedId} /> : null}
        </ScreenScroll>
      )}
      <CreateProjectModal
        visible={creating}
        onClose={() => setCreating(false)}
        onCreated={(project) => {
          setCreating(false);
          setProjects((current) => [...current, project]);
          setSelectedId(project.id);
        }}
      />
    </Screen>
  );
}

function ProjectGroup({
  title,
  projects,
  all,
  onOpen,
}: {
  title: string;
  projects: Project[];
  all: Project[];
  onOpen: (id: number) => void;
}) {
  const styles = useStyles(makeStyles);
  const { colors } = useTheme();
  const { gutter, isTablet } = useLayout();
  // Подпроекты показываем вложенно внутри карточки родителя (до 2 уровней).
  const childrenOf = (id: number) => all.filter((item) => item.parent_id === id);
  return (
    <View>
      <SectionHeader title={title} count={projects.length} />
      <View style={[styles.grid, { paddingHorizontal: gutter }]}>
        {projects.map((project) => (
          <View key={project.id} style={[styles.gridItem, isTablet && styles.gridItemHalf]}>
            <ProjectCard project={project} onOpen={onOpen} />
            {renderChildren(project.id, 1)}
          </View>
        ))}
      </View>
    </View>
  );

  function renderChildren(parentId: number, depth: number) {
    return childrenOf(parentId).map((child) => (
      <View key={child.id} style={{ marginLeft: 14 * depth, marginTop: 6 }}>
        <ProjectCard project={child} onOpen={onOpen} compact />
        {renderChildren(child.id, depth + 1)}
      </View>
    ));
  }
}

function ProjectCard({ project, onOpen, compact = false }: { project: Project; onOpen: (id: number) => void; compact?: boolean }) {
  const styles = useStyles(makeStyles);
  const { colors } = useTheme();
  return (
    <Pressable onPress={() => onOpen(project.id)} style={({ pressed }) => [pressed && styles.pressed]}>
      <GlassCard style={compact ? styles.compactCard : undefined}>
        <View style={styles.projectRow}>
          {compact ? <Feather name="corner-down-right" size={15} color={colors.textSubtle} /> : null}
          <View style={[styles.projectIcon, compact && styles.projectIconSmall, { backgroundColor: project.color || colors.primary }]}>
            <Text style={styles.projectIconText}>{project.name.slice(0, 1).toUpperCase()}</Text>
          </View>
          <View style={styles.projectContent}>
            <Text style={styles.projectName} numberOfLines={1}>{project.name}</Text>
            {!compact ? (
              <Text style={styles.projectDescription} numberOfLines={2}>{project.description || "Без описания"}</Text>
            ) : null}
            <Text style={styles.members}>{membersLabel(project.member_ids.length)}</Text>
          </View>
          <Feather name="chevron-right" size={20} color={colors.textSubtle} />
        </View>
      </GlassCard>
    </Pressable>
  );
}

function ProjectDetail({
  project,
  allProjects,
  openTask,
  onBack,
  onChanged,
  onCreated,
  onArchived,
  onOpenProject,
  onImmersiveChange,
}: {
  project: Project;
  allProjects: Project[];
  openTask: (taskId: number) => void;
  onBack: () => void;
  onChanged: (project: Project) => void;
  onCreated: (project: Project) => void;
  onArchived: () => void;
  onOpenProject: (id: number) => void;
  onImmersiveChange?: (immersive: boolean) => void;
}) {
  const { token, user } = useAuth();
  const { colors } = useTheme();
  const styles = useStyles(makeStyles);
  const { gutter, isWide } = useLayout();
  const canManage = canManageProject(project, user);
  const [tasks, setTasks] = useState<TaskListItem[]>([]);
  const [members, setMembers] = useState<User[]>([]);
  const [directory, setDirectory] = useState<User[]>([]);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviting, setInviting] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [actionError, setActionError] = useState("");
  const [creatingTask, setCreatingTask] = useState(false);
  const [creatingSub, setCreatingSub] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const [bulkOpen, setBulkOpen] = useState(false);

  // Глубина в дереве: 0 — корень, 1 — подпроект, 2 — подподпроект (дальше нельзя).
  const depth = (() => {
    let level = 0;
    let current = project;
    const guard = new Set<number>();
    while (current.parent_id && !guard.has(current.id)) {
      guard.add(current.id);
      const parent = allProjects.find((item) => item.id === current.parent_id);
      if (!parent) break;
      current = parent;
      level += 1;
    }
    return level;
  })();
  const subprojects = allProjects.filter((item) => item.parent_id === project.id);
  const isRoot = !project.parent_id;

  const load = useCallback(async () => {
    if (!token) return;
    setError("");
    try {
      const [projectTasks, projectMembers, users] = await Promise.all([
        api.projectTasks(token, project.id),
        api.projectMembers(token, project.id),
        // Корпоративный справочник нужен только тому, кто может добавлять сотрудников.
        canManage && !project.is_personal ? api.users(token) : Promise.resolve<User[]>([]),
      ]);
      setTasks(projectTasks);
      setMembers(projectMembers);
      setDirectory(users);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Ошибка загрузки проекта");
    } finally {
      setLoading(false);
    }
  }, [canManage, project.id, project.is_personal, token]);

  useEffect(() => {
    setLoading(true);
    void load();
  }, [load]);

  const addMember = async (member: { user_id: number } | { email: string }) => {
    if (!token) return;
    setActionError("");
    setInviting(true);
    try {
      const updated = await api.addProjectMember(token, project.id, member);
      onChanged(updated);
      setMembers(await api.projectMembers(token, project.id));
      setInviteEmail("");
    } catch (caught) {
      setActionError(caught instanceof Error ? caught.message : "Не удалось добавить участника");
    } finally {
      setInviting(false);
    }
  };

  const removeMember = (member: User) => {
    confirmAction("Убрать участника?", `${member.full_name} потеряет доступ к задачам проекта.`, "Убрать", () => {
      void (async () => {
        if (!token) return;
        setActionError("");
        try {
          await api.removeProjectMember(token, project.id, member.id);
          setMembers((current) => current.filter((item) => item.id !== member.id));
          onChanged({ ...project, member_ids: project.member_ids.filter((id) => id !== member.id) });
        } catch (caught) {
          setActionError(caught instanceof Error ? caught.message : "Не удалось убрать участника");
        }
      })();
    });
  };

  const archive = () => {
    confirmAction("Архивировать проект?", "Он исчезнет из активного списка, но данные сохранятся.", "Архивировать", () => {
      void (async () => {
        if (!token) return;
        try {
          await api.updateProject(token, project.id, { is_archived: true });
          onArchived();
        } catch (caught) {
          setActionError(caught instanceof Error ? caught.message : "Не удалось архивировать проект");
        }
      })();
    });
  };

  const candidates = directory.filter((item) => !members.some((member) => member.id === item.id));
  const emailValid = /^\S+@\S+\.\S+$/.test(inviteEmail.trim());

  // Сообщаем приложению, что чат открыт: нижняя навигация прячется,
  // чтобы поле ввода не перекрывалось ей и клавиатурой.
  useEffect(() => {
    onImmersiveChange?.(chatOpen);
    return () => onImmersiveChange?.(false);
  }, [chatOpen, onImmersiveChange]);

  // Аппаратная «назад»: сначала закрываем чат, затем выходим из проекта.
  useBackHandler(
    useCallback(() => {
      if (chatOpen) {
        setChatOpen(false);
        return true;
      }
      onBack();
      return true;
    }, [chatOpen, onBack]),
  );

  if (chatOpen && isRoot) {
    return <ProjectChat project={project} onBack={() => setChatOpen(false)} />;
  }

  const membersBlock = (
    <View>
      <SectionHeader title="Участники" count={members.length} />
      <View style={{ paddingHorizontal: gutter }}>
        <GlassCard padded={false}>
          {members.map((member, index) => (
            <View key={member.id} style={[styles.memberRow, index > 0 && styles.memberDivider]}>
              <Avatar name={member.full_name} size={36} />
              <View style={styles.memberMain}>
                <Text style={styles.memberName}>{member.full_name}</Text>
                <Text style={styles.memberRole}>
                  {member.id === project.owner_id ? "Владелец" : roleLabels[member.role]}
                </Text>
              </View>
              {canManage && member.id !== project.owner_id ? (
                <IconButton icon="x" label={`Убрать ${member.full_name}`} size={34} color={colors.danger} onPress={() => removeMember(member)} />
              ) : null}
            </View>
          ))}
        </GlassCard>
        {canManage && project.is_personal ? (
          <View style={styles.invite}>
            <Field
              label="Пригласить по email"
              value={inviteEmail}
              onChangeText={(value) => {
                setInviteEmail(value);
                setActionError("");
              }}
              placeholder="friend@example.com"
              autoCapitalize="none"
              keyboardType="email-address"
              hint="Человек должен быть зарегистрирован в Elite Task."
            />
            <PrimaryButton
              compact
              icon="user-plus"
              title="Пригласить"
              loading={inviting}
              disabled={!emailValid}
              onPress={() => void addMember({ email: inviteEmail.trim().toLowerCase() })}
            />
          </View>
        ) : null}
        {canManage && !project.is_personal && candidates.length ? (
          <View style={styles.candidates}>
            <Text style={styles.candidatesTitle}>Добавить сотрудника</Text>
            <View style={styles.chips}>
              {candidates.map((candidate) => (
                <Chip key={candidate.id} icon="plus" label={candidate.full_name} onPress={() => void addMember({ user_id: candidate.id })} />
              ))}
            </View>
          </View>
        ) : null}
        {actionError ? <ErrorText>{actionError}</ErrorText> : null}
        {canManage ? (
          <View style={styles.archive}>
            <SecondaryButton danger icon="archive" title="Архивировать проект" onPress={archive} />
          </View>
        ) : null}
      </View>
    </View>
  );

  const tasksBlock = (
    <View style={styles.flex}>
      <SectionHeader title="Задачи" count={tasks.length} actionLabel={isCompanyManager(user?.role) ? "+ Задача" : undefined} onAction={isCompanyManager(user?.role) ? () => setCreatingTask(true) : undefined} />
      {canManage && !project.is_personal ? (
        <View style={{ paddingHorizontal: gutter, marginBottom: spacing.sm, alignItems: "flex-start" }}>
          <SecondaryButton icon="users" title="Массовая задача" onPress={() => setBulkOpen(true)} />
        </View>
      ) : null}
      {subprojects.length ? (
        <View style={{ paddingHorizontal: gutter, marginBottom: spacing.sm }}>
          <Text style={styles.subprojectsTitle}>Подпроекты</Text>
          <View style={styles.subprojects}>
            {subprojects.map((sub) => (
              <Chip key={sub.id} icon="corner-down-right" label={sub.name} color={sub.color} onPress={() => onOpenProject(sub.id)} />
            ))}
          </View>
        </View>
      ) : null}
      {tasks.length ? (
        tasks.map((item) => <TaskCard key={item.id} task={item} onPress={() => openTask(item.id)} />)
      ) : (
        <EmptyState title="Проект пуст" text="Создайте первую задачу — она сразу появится и в вашем списке." />
      )}
    </View>
  );

  return (
    <Screen>
      <PageHeader
        eyebrow={project.parent_id ? "Подпроект" : project.is_personal ? "Личный проект" : "Проект компании"}
        title={project.name}
        subtitle={project.description || undefined}
        action={
          <View style={styles.headerActions}>
            {isRoot ? <IconButton icon="message-circle" label="Чат проекта" onPress={() => setChatOpen(true)} /> : null}
            {canManage ? <IconButton icon="edit-2" label="Настройки проекта" onPress={() => setEditing(true)} /> : null}
            {depth < 2 ? <IconButton icon="folder-plus" label="Создать подпроект" onPress={() => setCreatingSub(true)} /> : null}
            <IconButton icon="arrow-left" label="Назад к проектам" onPress={onBack} />
          </View>
        }
      />
      {loading ? (
        <LoadingState />
      ) : error ? (
        <ErrorState message={error} retry={() => void load()} />
      ) : (
        <ScreenScroll>
          {isWide ? (
            <View style={styles.columns}>
              <View style={styles.mainColumn}>{tasksBlock}</View>
              <View style={styles.sideColumn}>{membersBlock}</View>
            </View>
          ) : (
            <>
              {tasksBlock}
              {membersBlock}
            </>
          )}
        </ScreenScroll>
      )}
      <TaskFormModal
        visible={creatingTask}
        initialProjectId={project.id}
        onClose={() => setCreatingTask(false)}
        onCreated={(taskId) => {
          setCreatingTask(false);
          openTask(taskId);
        }}
      />
      <CreateProjectModal
        visible={creatingSub}
        parentId={project.id}
        onClose={() => setCreatingSub(false)}
        onCreated={(created) => {
          setCreatingSub(false);
          onCreated(created);
          onOpenProject(created.id);
        }}
      />
      <EditProjectModal
        visible={editing}
        project={project}
        onClose={() => setEditing(false)}
        onSaved={(updated) => {
          setEditing(false);
          onChanged(updated);
        }}
      />
      <BulkTaskModal
        visible={bulkOpen}
        project={project}
        members={members}
        onClose={() => setBulkOpen(false)}
        onCreated={() => {
          setBulkOpen(false);
          void load();
        }}
      />
    </Screen>
  );
}

/** Редактирование названия, описания и цвета проекта (руководство компании). */
function EditProjectModal({
  visible,
  project,
  onClose,
  onSaved,
}: {
  visible: boolean;
  project: Project;
  onClose: () => void;
  onSaved: (project: Project) => void;
}) {
  const { token } = useAuth();
  const styles = useStyles(makeStyles);
  const [name, setName] = useState(project.name);
  const [description, setDescription] = useState(project.description);
  const [color, setColor] = useState(project.color || projectColors[0]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (visible) {
      setName(project.name);
      setDescription(project.description);
      setColor(project.color || projectColors[0]);
      setError("");
    }
  }, [project, visible]);

  const submit = async () => {
    if (!token || !name.trim()) return;
    setSaving(true);
    setError("");
    try {
      const updated = await api.updateProject(token, project.id, {
        name: name.trim(),
        description: description.trim(),
        color,
      });
      onSaved(updated);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Не удалось сохранить проект");
    } finally {
      setSaving(false);
    }
  };

  return (
    <ModalScreen visible={visible} onClose={onClose} title="Настройки проекта">
      <Field label="Название" value={name} onChangeText={setName} placeholder="Название проекта" />
      <Field
        label="Описание"
        value={description}
        onChangeText={setDescription}
        placeholder="Цель и границы проекта"
        multiline
        style={styles.multiline}
      />
      <Text style={styles.colorLabel}>Цвет</Text>
      <View style={styles.colors}>
        {projectColors.map((item) => (
          <Pressable
            key={item}
            accessibilityLabel={`Цвет ${item}`}
            onPress={() => setColor(item)}
            style={[styles.swatch, { backgroundColor: item }, color === item && styles.swatchActive]}
          />
        ))}
      </View>
      {error ? <ErrorText>{error}</ErrorText> : null}
      <PrimaryButton title="Сохранить" onPress={() => void submit()} loading={saving} disabled={!name.trim()} />
    </ModalScreen>
  );
}

/**
 * Массовая задача: одна и та же задача сразу нескольким сотрудникам,
 * с необязательным ежедневным или еженедельным повторением.
 */
function BulkTaskModal({
  visible,
  project,
  members,
  onClose,
  onCreated,
}: {
  visible: boolean;
  project: Project;
  members: User[];
  onClose: () => void;
  onCreated: () => void;
}) {
  const { token } = useAuth();
  const { colors } = useTheme();
  const styles = useStyles(makeStyles);
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [assigneeIds, setAssigneeIds] = useState<number[]>([]);
  const [dueDay, setDueDay] = useState("");
  const [priority, setPriority] = useState<TaskPriority>("medium");
  const [repeat, setRepeat] = useState<"none" | "daily" | "weekly">("none");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [templates, setTemplates] = useState<RecurringTemplate[]>([]);

  useEffect(() => {
    if (!visible || !token) return;
    setError("");
    void api
      .recurringTemplates(token)
      .then((items) => setTemplates(items.filter((item) => item.project_id === project.id && item.is_active)))
      .catch(() => setTemplates([]));
  }, [project.id, token, visible]);

  const toggleAssignee = (id: number) =>
    setAssigneeIds((current) => (current.includes(id) ? current.filter((value) => value !== id) : [...current, id]));

  const submit = async () => {
    if (!token || title.trim().length < 2 || !assigneeIds.length) return;
    if (dueDay && !isValidDayKey(dueDay)) {
      setError("Укажите срок в формате ГГГГ-ММ-ДД");
      return;
    }
    setSaving(true);
    setError("");
    try {
      if (repeat === "none") {
        await api.createTasksBulk(token, {
          project_id: project.id,
          title: title.trim(),
          description: description.trim(),
          assignee_ids: assigneeIds,
          due_at: dueDay ? dayToDueIso(dueDay) : null,
          priority,
        });
      } else {
        await api.createRecurringTemplate(token, {
          project_id: project.id,
          title: title.trim(),
          description: description.trim(),
          assignee_ids: assigneeIds,
          priority,
          interval: repeat,
        });
      }
      setTitle("");
      setDescription("");
      setAssigneeIds([]);
      setDueDay("");
      setRepeat("none");
      onCreated();
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Не удалось создать задачи");
    } finally {
      setSaving(false);
    }
  };

  const disableTemplate = (templateId: number) => {
    if (!token) return;
    void api
      .deleteRecurringTemplate(token, templateId)
      .then(() => setTemplates((current) => current.filter((item) => item.id !== templateId)))
      .catch((caught: unknown) => setError(caught instanceof Error ? caught.message : "Не удалось отключить повторение"));
  };

  const candidates = members.filter((item) => item.role !== "personal");

  return (
    <ModalScreen visible={visible} onClose={onClose} title="Массовая задача">
      <Text style={styles.hint}>
        Задача создастся отдельно для каждого выбранного сотрудника проекта «{project.name}».
      </Text>
      <Field label="Название" value={title} onChangeText={setTitle} placeholder="Например, Проверить ответы клиентам" />
      <Field
        label="Описание"
        value={description}
        onChangeText={setDescription}
        placeholder="Что именно нужно сделать"
        multiline
        style={styles.multiline}
      />
      <FieldLabel icon="users">Исполнители</FieldLabel>
      <View style={styles.chips}>
        {candidates.map((member) => (
          <Chip
            key={member.id}
            icon={assigneeIds.includes(member.id) ? "check" : "plus"}
            label={member.full_name}
            active={assigneeIds.includes(member.id)}
            onPress={() => toggleAssignee(member.id)}
          />
        ))}
      </View>
      <DayPicker value={dueDay} onChange={setDueDay} />
      <PriorityPicker value={priority} onChange={setPriority} />
      <FieldLabel icon="repeat">Повторение</FieldLabel>
      <Segmented
        options={[
          { value: "none", label: "Без повторения" },
          { value: "daily", label: "Ежедневно" },
          { value: "weekly", label: "Еженедельно" },
        ]}
        value={repeat}
        onChange={setRepeat}
      />
      {repeat !== "none" ? (
        <Text style={styles.hint}>
          Задачи будут создаваться автоматически: первый запуск — в течение 15 минут, далее по расписанию.
        </Text>
      ) : null}
      {error ? <ErrorText>{error}</ErrorText> : null}
      <PrimaryButton
        title={repeat === "none" ? `Создать ${assigneeIds.length || ""} задач` : "Включить повторяющуюся задачу"}
        icon="plus"
        onPress={() => void submit()}
        loading={saving}
        disabled={title.trim().length < 2 || !assigneeIds.length}
      />
      {templates.length ? (
        <View style={{ marginTop: spacing.lg, gap: 8 }}>
          <FieldLabel icon="repeat">Активные повторения</FieldLabel>
          {templates.map((template) => (
            <View key={template.id} style={styles.templateRow}>
              <View style={{ flex: 1 }}>
                <Text style={[styles.templateTitle, { color: colors.text }]}>{template.title}</Text>
                <Text style={[styles.templateMeta, { color: colors.textMuted }]}>
                  {template.interval === "daily" ? "ежедневно" : "еженедельно"} · исполнителей: {template.assignee_ids.length}
                </Text>
              </View>
              <SecondaryButton danger title="Отключить" onPress={() => disableTemplate(template.id)} />
            </View>
          ))}
        </View>
      ) : null}
    </ModalScreen>
  );
}

function CreateProjectModal({
  visible,
  onClose,
  onCreated,
  parentId,
}: {
  visible: boolean;
  onClose: () => void;
  onCreated: (project: Project) => void;
  /** Если задан — создаём подпроект внутри этого проекта. */
  parentId?: number;
}) {
  const { token, user } = useAuth();
  const styles = useStyles(makeStyles);
  // Корпоративные проекты создают только leader/admin; остальным — сразу личный.
  const canCreateCorporate = isCompanyManager(user?.role);
  const [kind, setKind] = useState<"personal" | "company">(canCreateCorporate ? "company" : "personal");
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [color, setColor] = useState<string>(projectColors[0]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const submit = async () => {
    if (!token || !name.trim()) return;
    setSaving(true);
    setError("");
    try {
      const project = await api.createProject(token, {
        name: name.trim(),
        description: description.trim(),
        is_personal: parentId ? false : !canCreateCorporate || kind === "personal",
        color,
        ...(parentId ? { parent_id: parentId } : {}),
      });
      setName("");
      setDescription("");
      onCreated(project);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Не удалось создать проект");
    } finally {
      setSaving(false);
    }
  };

  return (
    <ModalScreen visible={visible} onClose={onClose} title={parentId ? "Новый подпроект" : "Новый проект"}>
      {canCreateCorporate && !parentId ? (
        <Segmented
          options={[
            { value: "company", label: "Компания", icon: "briefcase" },
            { value: "personal", label: "Личный", icon: "user" },
          ]}
          value={kind}
          onChange={setKind}
        />
      ) : null}
      <Field label="Название" value={name} onChangeText={setName} placeholder={parentId ? "Например, Филиал или Направление" : "Например, Дом или Поступление 2028"} />
      <Field
        label="Описание"
        value={description}
        onChangeText={setDescription}
        placeholder="Цель и границы проекта"
        multiline
        style={styles.multiline}
      />
      <Text style={styles.colorLabel}>Цвет</Text>
      <View style={styles.colors}>
        {projectColors.map((item) => (
          <Pressable
            key={item}
            accessibilityLabel={`Цвет ${item}`}
            onPress={() => setColor(item)}
            style={[styles.swatch, { backgroundColor: item }, color === item && styles.swatchActive]}
          />
        ))}
      </View>
      <Text style={styles.hint}>
        {parentId
          ? "Подпроект наследует участников основного проекта. Внутри можно создать ещё один уровень."
          : !canCreateCorporate || kind === "personal"
            ? "Личным проектом управляете только вы. Пригласить можно по email."
            : "Проект компании: участников добавляют руководитель и администратор."}
      </Text>
      {error ? <ErrorText>{error}</ErrorText> : null}
      <PrimaryButton title={parentId ? "Создать подпроект" : "Создать проект"} onPress={() => void submit()} loading={saving} disabled={!name.trim()} />
    </ModalScreen>
  );
}

const makeStyles = (colors: Palette) =>
  StyleSheet.create({
    flex: { flex: 1 },
    pressed: { opacity: 0.8 },
    grid: { flexDirection: "row", flexWrap: "wrap", marginHorizontal: -6 },
    gridItem: { width: "100%", paddingHorizontal: 6, marginBottom: spacing.sm + 4 },
    gridItemHalf: { width: "50%" },
    projectRow: { flexDirection: "row", alignItems: "center", gap: 14 },
    projectIcon: { width: 46, height: 46, borderRadius: 15, alignItems: "center", justifyContent: "center" },
    projectIconText: { color: "#FFFFFF", fontSize: 19, fontFamily: fonts.extrabold },
    projectContent: { flex: 1 },
    projectName: { color: colors.text, fontSize: 16, fontFamily: fonts.bold },
    projectDescription: { color: colors.textMuted, fontSize: 13, lineHeight: 18, fontFamily: fonts.medium, marginTop: 3 },
    members: { color: colors.primaryText, fontSize: 12, fontFamily: fonts.bold, marginTop: 6 },
    columns: { flexDirection: "row", gap: spacing.md },
    mainColumn: { flex: 3 },
    sideColumn: { flex: 2 },
    memberRow: { minHeight: 60, paddingHorizontal: 14, flexDirection: "row", alignItems: "center", gap: 12 },
    memberDivider: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.border },
    memberMain: { flex: 1 },
    memberName: { color: colors.text, fontSize: 14, fontFamily: fonts.bold },
    memberRole: { color: colors.textMuted, fontSize: 12, fontFamily: fonts.medium, marginTop: 2 },
    invite: { marginTop: spacing.md, gap: spacing.sm, alignItems: "flex-start" },
    candidates: { marginTop: spacing.md },
    candidatesTitle: { color: colors.textMuted, fontSize: 12, fontFamily: fonts.bold, marginBottom: spacing.sm },
    chips: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
    archive: { marginTop: spacing.lg, alignItems: "flex-start" },
    multiline: { minHeight: 96, paddingTop: 14, textAlignVertical: "top" },
    colorLabel: { color: colors.text, fontSize: 13, fontFamily: fonts.bold },
    compactCard: { paddingVertical: 8 },
    projectIconSmall: { width: 34, height: 34, borderRadius: 11 },
    headerActions: { flexDirection: "row", alignItems: "center", gap: 8 },
    subprojectsTitle: { color: colors.textMuted, fontSize: 12, fontFamily: fonts.bold, marginBottom: 8 },
    subprojects: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
    templateRow: {
      flexDirection: "row",
      alignItems: "center",
      gap: 10,
      padding: 12,
      borderRadius: radius.md,
      borderWidth: 1,
      borderColor: colors.border,
      backgroundColor: colors.surface,
    },
    templateTitle: { fontSize: 14, fontFamily: fonts.bold },
    templateMeta: { fontSize: 12, fontFamily: fonts.medium, marginTop: 2 },
    colors: { flexDirection: "row", gap: 12, flexWrap: "wrap" },
    swatch: { width: 34, height: 34, borderRadius: radius.pill, borderWidth: 3, borderColor: "transparent" },
    swatchActive: { borderColor: colors.text },
    hint: { color: colors.textMuted, fontSize: 12, lineHeight: 18, fontFamily: fonts.medium },
  });
