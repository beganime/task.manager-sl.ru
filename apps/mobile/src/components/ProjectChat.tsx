import { Feather } from "@expo/vector-icons";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  FlatList,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";

import { api, avatarUrl } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { Avatar, IconButton, LoadingState, PageHeader, Screen } from "./ui";
import { fonts, radius, spacing, useStyles, useTheme, type Palette } from "../theme";
import type { Project, ProjectMessage } from "../types";
import { useSafeAreaInsets } from "react-native-safe-area-context";

const POLL_MS = 4000;

/** Текстовый чат основного проекта: сообщения обновляются сами каждые несколько секунд. */
export function ProjectChat({ project, onBack }: { project: Project; onBack: () => void }) {
  const { token, user, avatarVersion } = useAuth();
  const { colors } = useTheme();
  const styles = useStyles(makeStyles);
  // Нижняя системная панель жестов не должна перекрывать поле ввода.
  const insets = useSafeAreaInsets();
  const [messages, setMessages] = useState<ProjectMessage[]>([]);
  const [loading, setLoading] = useState(true);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const listRef = useRef<FlatList<ProjectMessage>>(null);
  // Последний известный id — догружаем только новые сообщения.
  const lastId = useRef(0);

  const load = useCallback(
    async (initial = false) => {
      if (!token) return;
      try {
        const items = await api.projectMessages(token, project.id, initial ? 0 : lastId.current);
        if (items.length) {
          const last = items[items.length - 1];
          if (last) lastId.current = last.id;
          // Дедупликация по id: опрос мог вернуть сообщение, которое мы уже
          // добавили локально сразу после отправки.
          setMessages((current) => {
            if (initial) return items;
            const known = new Set(current.map((message) => message.id));
            const fresh = items.filter((message) => !known.has(message.id));
            return fresh.length ? [...current, ...fresh] : current;
          });
        }
      } catch {
        // Чат не критичен: при обрыве сети просто повторим через несколько секунд.
      } finally {
        setLoading(false);
      }
    },
    [project.id, token],
  );

  useEffect(() => {
    lastId.current = 0;
    setMessages([]);
    setLoading(true);
    void load(true);
    const timer = setInterval(() => void load(), POLL_MS);
    return () => clearInterval(timer);
  }, [load]);

  const send = async () => {
    const body = draft.trim();
    if (!token || !body || sending) return;
    setSending(true);
    setDraft("");
    try {
      const message = await api.sendProjectMessage(token, project.id, body);
      lastId.current = Math.max(lastId.current, message.id);
      setMessages((current) => (current.some((item) => item.id === message.id) ? current : [...current, message]));
    } catch {
      // Не отправилось — возвращаем текст в поле, чтобы не потерять.
      setDraft(body);
    } finally {
      setSending(false);
    }
  };

  const dayLabel = (iso: string) =>
    new Date(iso).toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit" });

  return (
    <Screen>
      <PageHeader
        eyebrow="Чат проекта"
        title={project.name}
        subtitle="Только текстовые сообщения — для файлов есть задачи"
        action={<IconButton icon="arrow-left" label="Назад к проекту" onPress={onBack} />}
      />
      <KeyboardAvoidingView
        style={styles.flex}
        behavior={Platform.OS === "ios" ? "padding" : undefined}
        keyboardVerticalOffset={Platform.OS === "ios" ? 8 : 0}
      >
        {loading ? (
          <LoadingState />
        ) : (
          <FlatList
            ref={listRef}
            data={messages}
            keyExtractor={(item) => String(item.id)}
            contentContainerStyle={styles.list}
            onContentSizeChange={() => listRef.current?.scrollToEnd({ animated: false })}
            ListEmptyComponent={
              <View style={styles.empty}>
                <Feather name="message-circle" size={28} color={colors.textSubtle} />
                <Text style={styles.emptyText}>Сообщений пока нет — начните разговор первым.</Text>
              </View>
            }
            renderItem={({ item }) => {
              const own = item.author.id === user?.id;
              return (
                <View style={[styles.row, own && styles.rowOwn]}>
                  {!own ? (
                    <Avatar
                      name={item.author.full_name}
                      size={30}
                      uri={item.author.has_avatar && token ? avatarUrl(item.author.id, token, avatarVersion) : null}
                    />
                  ) : null}
                  <View style={[styles.bubble, own ? styles.bubbleOwn : styles.bubbleOther]}>
                    {!own ? <Text style={styles.author}>{item.author.full_name}</Text> : null}
                    <Text style={[styles.body, own && styles.bodyOwn]}>{item.body}</Text>
                    <Text style={[styles.time, own && styles.timeOwn]}>{dayLabel(item.created_at)}</Text>
                  </View>
                </View>
              );
            }}
          />
        )}
        <View style={[styles.composer, { paddingBottom: Math.max(insets.bottom, spacing.md) }]}>
          <TextInput
            value={draft}
            onChangeText={setDraft}
            placeholder="Сообщение команде…"
            placeholderTextColor={colors.textSubtle}
            style={styles.input}
            multiline
            maxLength={2000}
            onSubmitEditing={() => void send()}
          />
          <Pressable
            accessibilityRole="button"
            accessibilityLabel="Отправить сообщение"
            disabled={!draft.trim() || sending}
            onPress={() => void send()}
            style={({ pressed }) => [styles.send, (!draft.trim() || sending) && styles.sendDisabled, pressed && { opacity: 0.85 }]}
          >
            <Feather name="send" size={17} color={colors.onPrimary} />
          </Pressable>
        </View>
      </KeyboardAvoidingView>
    </Screen>
  );
}

const makeStyles = (colors: Palette) =>
  StyleSheet.create({
    flex: { flex: 1 },
    list: { padding: spacing.md, gap: spacing.sm, flexGrow: 1 },
    empty: { flex: 1, alignItems: "center", justifyContent: "center", gap: 10, paddingVertical: 60 },
    emptyText: { color: colors.textMuted, fontSize: 13, fontFamily: fonts.medium, textAlign: "center", maxWidth: 260 },
    row: { flexDirection: "row", alignItems: "flex-end", gap: 8 },
    rowOwn: { justifyContent: "flex-end" },
    bubble: { maxWidth: "78%", borderRadius: radius.lg, paddingHorizontal: 13, paddingVertical: 9 },
    bubbleOther: { backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border, borderBottomLeftRadius: 6 },
    bubbleOwn: { backgroundColor: colors.primary, borderBottomRightRadius: 6 },
    author: { color: colors.primaryText, fontSize: 11, fontFamily: fonts.bold, marginBottom: 2 },
    body: { color: colors.text, fontSize: 14, lineHeight: 20, fontFamily: fonts.medium },
    bodyOwn: { color: colors.onPrimary },
    time: { color: colors.textSubtle, fontSize: 10, fontFamily: fonts.medium, marginTop: 3, alignSelf: "flex-end" },
    timeOwn: { color: "rgba(255,255,255,0.75)" },
    composer: {
      flexDirection: "row",
      alignItems: "flex-end",
      gap: 10,
      padding: spacing.md,
      paddingBottom: spacing.lg,
      borderTopWidth: 1,
      borderTopColor: colors.border,
      backgroundColor: colors.surfaceSolid,
    },
    input: {
      flex: 1,
      maxHeight: 110,
      borderRadius: radius.md,
      borderWidth: 1,
      borderColor: colors.border,
      backgroundColor: colors.surface,
      color: colors.text,
      paddingHorizontal: 13,
      paddingVertical: 10,
      fontSize: 14,
      fontFamily: fonts.medium,
    },
    send: {
      width: 42,
      height: 42,
      borderRadius: 21,
      alignItems: "center",
      justifyContent: "center",
      backgroundColor: colors.primary,
    },
    sendDisabled: { opacity: 0.45 },
  });
