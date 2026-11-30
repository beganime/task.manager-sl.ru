import { Feather } from "@expo/vector-icons";
import { useEffect, useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";

import { api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { fonts, radius, spacing, useStyles, useTheme, type Palette } from "../theme";
import { priorityLabels, type TaskListItem } from "../types";
import { EmptyState, ErrorText, GlassCard, ModalScreen, PrimaryButton, SecondaryButton } from "./ui";

export function OverloadModal({
  visible,
  onClose,
  onSent,
}: {
  visible: boolean;
  onClose: () => void;
  onSent: (message: string) => void;
}) {
  const { token } = useAuth();
  const { colors } = useTheme();
  const styles = useStyles(makeStyles);
  const [tasks, setTasks] = useState<TaskListItem[]>([]);
  const [selected, setSelected] = useState<number[]>([]);
  const [loading, setLoading] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!visible || !token) return;
    setLoading(true);
    setSelected([]);
    setError("");
    void api
      .tasks(token, "today")
      .then((items) => setTasks(items.filter((item) => item.status !== "done" && item.status !== "cancelled")))
      .catch((caught: unknown) => setError(caught instanceof Error ? caught.message : "Не удалось загрузить задачи"))
      .finally(() => setLoading(false));
  }, [token, visible]);

  const toggle = (id: number) => {
    setError("");
    setSelected((current) => {
      if (current.includes(id)) return current.filter((value) => value !== id);
      if (current.length >= 2) {
        setError("Можно выбрать не более двух задач");
        return current;
      }
      return [...current, id];
    });
  };

  const submit = async () => {
    if (!token || selected.length === 0) return;
    setSending(true);
    setError("");
    try {
      const report = await api.overloadReport(token, selected);
      onSent(`Предложение отправлено: ${report.manager.full_name} получил уведомление.`);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Не удалось отправить предложение");
    } finally {
      setSending(false);
    }
  };

  return (
    <ModalScreen
      visible={visible}
      onClose={onClose}
      eyebrow="Нагрузка дня"
      title="Я перегружен"
    >
      <Text style={styles.intro}>Выберите 1-2 задачи, которые можно перенести или делегировать</Text>
      {loading ? <Text style={styles.hint}>Загружаем задачи на сегодня…</Text> : null}
      {!loading && tasks.length === 0 ? (
        <EmptyState icon="check-circle" title="Нет задач для переноса" text="На сегодня нет активных задач со сроком." />
      ) : null}
      <View style={styles.list}>
        {tasks.map((task) => {
          const active = selected.includes(task.id);
          return (
            <Pressable
              key={task.id}
              accessibilityRole="checkbox"
              accessibilityState={{ checked: active }}
              onPress={() => toggle(task.id)}
              style={({ pressed }) => pressed && styles.pressed}
            >
              <GlassCard style={[styles.task, active && { borderColor: colors.primary, borderWidth: 1.5 }]}>
                <View style={[styles.check, active && { backgroundColor: colors.primary, borderColor: colors.primary }]}>
                  {active ? <Feather name="check" size={15} color={colors.onStrong} /> : null}
                </View>
                <View style={styles.content}>
                  <Text style={styles.title}>{task.title}</Text>
                  <Text style={styles.meta}>{priorityLabels[task.priority]} приоритет · {task.project_name}</Text>
                </View>
              </GlassCard>
            </Pressable>
          );
        })}
      </View>
      {error ? <ErrorText>{error}</ErrorText> : null}
      <View style={styles.actions}>
        <SecondaryButton title="Отмена" icon="x" onPress={onClose} />
        <View style={styles.flex}>
          <PrimaryButton
            title="Отправить предложение"
            icon="send"
            onPress={() => void submit()}
            loading={sending}
            disabled={selected.length === 0}
          />
        </View>
      </View>
    </ModalScreen>
  );
}

const makeStyles = (colors: Palette) =>
  StyleSheet.create({
    flex: { flex: 1 },
    intro: { color: colors.text, fontSize: 15, lineHeight: 22, fontFamily: fonts.semibold },
    hint: { color: colors.textMuted, fontSize: 13, fontFamily: fonts.medium },
    list: { gap: spacing.sm },
    pressed: { opacity: 0.78 },
    task: { flexDirection: "row", alignItems: "center", gap: 12, padding: 14 },
    check: {
      width: 24,
      height: 24,
      borderRadius: radius.sm,
      borderWidth: 1.5,
      borderColor: colors.border,
      alignItems: "center",
      justifyContent: "center",
    },
    content: { flex: 1 },
    title: { color: colors.text, fontSize: 14, fontFamily: fonts.bold },
    meta: { color: colors.textMuted, fontSize: 12, fontFamily: fonts.medium, marginTop: 4 },
    actions: { flexDirection: "row", alignItems: "center", gap: spacing.sm, marginTop: spacing.sm },
  });
