import { Feather } from "@expo/vector-icons";
import { useCallback, useEffect, useState } from "react";
import { Pressable, RefreshControl, StyleSheet, Text, View } from "react-native";

import { api, avatarUrl } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { TaskCard } from "../components/TaskCard";
import { TaskFormModal } from "../components/TaskFormModal";
import {
  Avatar,
  EmptyState,
  ErrorState,
  IconButton,
  LoadingState,
  PageHeader,
  PrimaryButton,
  Screen,
  ScreenScroll,
  SectionHeader,
} from "../components/ui";
import { plural } from "../lib/dates";
import { useBackHandler } from "../lib/hardwareBack";
import { useLayout } from "../lib/layout";
import { fonts, spacing, useStyles, type Palette } from "../theme";
import { roleLabels, type PresenceEntry, type TaskListItem } from "../types";

/** «Была в сети …» по метке последней активности. */
export function lastSeenLabel(iso: string | null): string {
  if (!iso) return "ещё не заходил(а)";
  const date = new Date(iso);
  const diff = Date.now() - date.getTime();
  if (diff < 60_000) return "только что";
  if (diff < 3_600_000) {
    const minutes = Math.floor(diff / 60_000);
    return `${minutes} ${plural(minutes, ["минуту", "минуты", "минут"])} назад`;
  }
  const today = new Date();
  const sameDay = date.toDateString() === today.toDateString();
  const time = date.toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });
  if (sameDay) return `сегодня в ${time}`;
  const yesterday = new Date(today.getTime() - 86_400_000);
  if (date.toDateString() === yesterday.toDateString()) return `вчера в ${time}`;
  return `${date.toLocaleDateString("ru-RU")} в ${time}`;
}

export function ActivityScreen({ onBack, openTask }: { onBack: () => void; openTask: (taskId: number) => void }) {
  const { token, avatarVersion } = useAuth();
  const styles = useStyles(makeStyles);
  const { gutter } = useLayout();
  const [entries, setEntries] = useState<PresenceEntry[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [selectedId, setSelectedId] = useState<number | null>(null);

  const load = useCallback(async () => {
    if (!token) return;
    setError("");
    try {
      setEntries(await api.teamPresence(token));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Ошибка загрузки");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [token]);

  useEffect(() => {
    void load();
  }, [load]);

  const selected = entries.find((entry) => entry.user.id === selectedId) ?? null;

  // Аппаратная «назад»: из задач сотрудника — к списку команды,
  // дальше нажатие уходит в общий обработчик и закрывает раздел.
  useBackHandler(
    useCallback(() => {
      if (selectedId !== null) {
        setSelectedId(null);
        return true;
      }
      return false;
    }, [selectedId]),
  );

  if (selected && token) {
    return <MemberTasks entry={selected} token={token} onBack={() => setSelectedId(null)} openTask={openTask} />;
  }

  return (
    <Screen>
      <PageHeader
        eyebrow="Только для руководителя"
        title="Активность команды"
        subtitle="Кто в сети, когда был в приложении и подключил ли Telegram"
        action={<IconButton icon="arrow-left" label="Назад" onPress={onBack} />}
      />
      {loading ? (
        <LoadingState />
      ) : error ? (
        <ErrorState message={error} retry={() => void load()} />
      ) : (
        <ScreenScroll
          refreshControl={
            <RefreshControl
              refreshing={refreshing}
              onRefresh={() => {
                setRefreshing(true);
                void load();
              }}
            />
          }
        >
          <View style={{ paddingHorizontal: gutter, gap: spacing.sm }}>
            {entries.map((entry) => (
              <Pressable
                key={entry.user.id}
                accessibilityRole="button"
                onPress={() => setSelectedId(entry.user.id)}
                style={({ pressed }) => [styles.row, pressed && { opacity: 0.85 }]}
              >
                <View style={styles.avatarWrap}>
                  <Avatar
                    name={entry.user.full_name}
                    size={42}
                    uri={entry.user.has_avatar && token ? avatarUrl(entry.user.id, token, avatarVersion) : null}
                  />
                  <View style={[styles.dot, entry.online ? styles.dotOnline : styles.dotOffline]} />
                </View>
                <View style={styles.flex}>
                  <Text style={styles.name} numberOfLines={1}>{entry.user.full_name}</Text>
                  <Text style={styles.meta} numberOfLines={1}>
                    {roleLabels[entry.user.role]} · {entry.online ? "в сети" : lastSeenLabel(entry.last_seen_at)}
                    {typeof entry.open_tasks === "number"
                      ? ` · ${entry.open_tasks} ${plural(entry.open_tasks, ["задача", "задачи", "задач"])}`
                      : ""}
                  </Text>
                </View>
                <View style={styles.badges}>
                  <Feather
                    name="send"
                    size={15}
                    color={entry.telegram_connected ? styles.telegramOn.color : styles.telegramOff.color}
                  />
                  <Feather name="chevron-right" size={17} color={styles.chevron.color} />
                </View>
              </Pressable>
            ))}
            {!entries.length ? <EmptyState icon="activity" title="Никого нет" text="Сотрудники появятся после первого входа." /> : null}
            <Text style={styles.hint}>
              Значок Telegram показывает, кто подключил уведомления в мессенджере. Нажмите на сотрудника,
              чтобы увидеть его задачи.
            </Text>
          </View>
        </ScreenScroll>
      )}
    </Screen>
  );
}

function MemberTasks({
  entry,
  token,
  onBack,
  openTask,
}: {
  entry: PresenceEntry;
  token: string;
  onBack: () => void;
  openTask: (taskId: number) => void;
}) {
  const styles = useStyles(makeStyles);
  const { gutter } = useLayout();
  const [tasks, setTasks] = useState<TaskListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [assignOpen, setAssignOpen] = useState(false);

  const load = useCallback(async () => {
    setError("");
    try {
      setTasks(await api.teamTasks(token, entry.user.id));
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Ошибка загрузки задач");
    } finally {
      setLoading(false);
    }
  }, [entry.user.id, token]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <Screen>
      <PageHeader
        eyebrow="Задачи сотрудника"
        title={entry.user.full_name}
        subtitle={entry.online ? "Сейчас в сети" : `Был(а) ${lastSeenLabel(entry.last_seen_at)}`}
        action={<IconButton icon="arrow-left" label="Назад к активности" onPress={onBack} />}
      />
      {loading ? (
        <LoadingState />
      ) : error ? (
        <ErrorState message={error} retry={() => void load()} />
      ) : (
        <ScreenScroll>
          <View style={{ paddingHorizontal: gutter, gap: spacing.sm }}>
            <PrimaryButton title="Назначить задачу" icon="plus" onPress={() => setAssignOpen(true)} />
            <SectionHeader title="Активные задачи" count={tasks.length} />
            {tasks.map((task) => (
              <TaskCard key={task.id} task={task} onPress={() => openTask(task.id)} />
            ))}
            {!tasks.length ? (
              <EmptyState icon="check-circle" title="Задач нет" text="У сотрудника нет активных задач в проектах компании." />
            ) : null}
          </View>
        </ScreenScroll>
      )}
      <TaskFormModal
        visible={assignOpen}
        initialAssigneeId={entry.user.id}
        onClose={() => setAssignOpen(false)}
        onCreated={(taskId) => {
          setAssignOpen(false);
          void load();
          openTask(taskId);
        }}
      />
    </Screen>
  );
}

const makeStyles = (colors: Palette) =>
  StyleSheet.create({
    flex: { flex: 1 },
    row: {
      flexDirection: "row",
      alignItems: "center",
      gap: 12,
      padding: 12,
      borderRadius: 18,
      backgroundColor: colors.surface,
      borderWidth: 1,
      borderColor: colors.border,
    },
    avatarWrap: { position: "relative" },
    dot: { position: "absolute", right: 0, bottom: 0, width: 12, height: 12, borderRadius: 6, borderWidth: 2, borderColor: colors.surfaceSolid },
    dotOnline: { backgroundColor: colors.success },
    dotOffline: { backgroundColor: colors.textSubtle },
    name: { color: colors.text, fontSize: 15, fontFamily: fonts.bold },
    meta: { color: colors.textMuted, fontSize: 12, fontFamily: fonts.medium, marginTop: 2 },
    badges: { flexDirection: "row", alignItems: "center", gap: 10 },
    telegramOn: { color: colors.primary },
    telegramOff: { color: colors.textSubtle },
    chevron: { color: colors.textSubtle },
    hint: { color: colors.textMuted, fontSize: 12, lineHeight: 18, fontFamily: fonts.medium, marginTop: spacing.sm },
  });
