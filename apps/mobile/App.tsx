import {
  Manrope_400Regular,
  Manrope_500Medium,
  Manrope_600SemiBold,
  Manrope_700Bold,
  Manrope_800ExtraBold,
  useFonts,
} from "@expo-google-fonts/manrope";
import { Feather } from "@expo/vector-icons";
import { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, Platform, Pressable, StatusBar, StyleSheet, Text, View } from "react-native";
import { SafeAreaProvider, useSafeAreaInsets } from "react-native-safe-area-context";

import { api } from "./src/api/client";
import { useRealtime, type RealtimeMessage } from "./src/api/realtime";
import { AuthProvider, useAuth } from "./src/auth/AuthContext";
import { BottomBar, SideNav, type TabKey } from "./src/components/BottomBar";
import { AppDrawer, DrawerProvider } from "./src/components/drawer";
import { Backdrop } from "./src/components/ui";
import { useBackHandler } from "./src/lib/hardwareBack";
import { useLayout } from "./src/lib/layout";
import { ActivityScreen } from "./src/screens/ActivityScreen";
import { CalendarScreen } from "./src/screens/CalendarScreen";
import { HomeScreen } from "./src/screens/HomeScreen";
import { InboxScreen } from "./src/screens/InboxScreen";
import { LoginScreen } from "./src/screens/LoginScreen";
import { ProjectsScreen } from "./src/screens/ProjectsScreen";
import { SearchScreen } from "./src/screens/SearchScreen";
import { SettingsScreen } from "./src/screens/SettingsScreen";
import { TaskDetailScreen } from "./src/screens/TaskDetailScreen";
import { TasksScreen } from "./src/screens/TasksScreen";
import { fonts, radius, spacing, ThemeProvider, useStyles, useTheme, type Palette } from "./src/theme";
import { roleLabels } from "./src/types";

export default function App() {
  return (
    <SafeAreaProvider>
      <ThemeProvider>
        <AuthProvider>
          <Shell />
        </AuthProvider>
      </ThemeProvider>
    </SafeAreaProvider>
  );
}

/** Общая оболочка: фон, статус-бар и выбор между входом и приложением. */
function Shell() {
  const { colors } = useTheme();
  const { token, initializing } = useAuth();
  const [fontsLoaded, fontError] = useFonts({
    Manrope_400Regular,
    Manrope_500Medium,
    Manrope_600SemiBold,
    Manrope_700Bold,
    Manrope_800ExtraBold,
  });
  // Если шрифт не загрузился (нет сети на вебе), продолжаем с системным — приложение важнее типографики.
  const ready = (fontsLoaded || fontError !== null) && !initializing;

  return (
    <View style={[styles.flex, { backgroundColor: colors.background }]}>
      <StatusBar barStyle={colors.statusBar} />
      <OrgThemeBridge />
      <Backdrop />
      {!ready ? (
        <View style={styles.center}>
          <ActivityIndicator size="large" color={colors.primary} />
        </View>
      ) : token ? (
        <AuthenticatedApp />
      ) : (
        <AuthScreens />
      )}
    </View>
  );
}

function AuthScreens() {
  return <LoginScreen />;
}

/** Подхватывает фирменные цвета компании из профиля и перекрашивает приложение. */
function OrgThemeBridge() {
  const { user } = useAuth();
  const { setOrgTheme } = useTheme();
  const org = user?.organization;
  useEffect(() => {
    setOrgTheme(
      org
        ? {
            primary_color: org.primary_color,
            background_color: org.background_color,
            surface_color: org.surface_color,
            text_color: org.text_color,
          }
        : null,
    );
  }, [org, setOrgTheme]);
  return null;
}

function AuthenticatedApp() {
  const { token, user } = useAuth();
  const { colors } = useTheme();
  const insets = useSafeAreaInsets();
  const { isWide } = useLayout();
  const appStyles = useStyles(makeStyles);
  const [tab, setTab] = useState<TabKey>("home");
  // Посещённые вкладки остаются смонтированными (keep-alive): переходы
  // мгновенные, состояние и данные экранов сохраняются, «назад» из задачи
  // возвращает ровно на тот экран, откуда её открыли.
  const [visitedTabs, setVisitedTabs] = useState<TabKey[]>(["home"]);
  const [taskStack, setTaskStack] = useState<number[]>([]);
  const [liveMessage, setLiveMessage] = useState("");
  const [unread, setUnread] = useState(0);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [activityOpen, setActivityOpen] = useState(false);
  // Полноэкранный режим (чат проекта): прячем нижнюю навигацию, чтобы поле
  // ввода и клавиатура занимали всю высоту экрана.
  const [immersive, setImmersive] = useState(false);
  // Счётчик обновлений: экраны перезагружают данные, когда приходит событие по WebSocket.
  const [liveVersion, setLiveVersion] = useState(0);

  const refreshUnread = useCallback(async () => {
    if (!token) return;
    try {
      const items = await api.notifications(token);
      setUnread(items.filter((item) => !item.is_read).length);
    } catch {
      // Счётчик не критичен: ошибку покажет сам экран входящих.
    }
  }, [token]);

  useEffect(() => {
    void refreshUnread();
  }, [refreshUnread]);

  const onLive = useCallback(
    (message: RealtimeMessage) => {
      setLiveMessage(message.data?.title ?? "Новое уведомление");
      setLiveVersion((value) => value + 1);
      void refreshUnread();
    },
    [refreshUnread],
  );
  useRealtime(token, onLive);

  useEffect(() => {
    if (!liveMessage) return;
    const timeout = setTimeout(() => setLiveMessage(""), 4000);
    return () => clearTimeout(timeout);
  }, [liveMessage]);

  const openTask = useCallback((taskId: number) => {
    setTaskStack((current) => (current[current.length - 1] === taskId ? current : [...current, taskId]));
  }, []);

  // Глубокая ссылка из Telegram-уведомления: app.html?task=123 сразу открывает задачу.
  useEffect(() => {
    if (Platform.OS !== "web" || typeof window === "undefined") return;
    const raw = new URLSearchParams(window.location.search).get("task");
    const taskId = raw ? Number.parseInt(raw, 10) : Number.NaN;
    if (!Number.isFinite(taskId) || taskId <= 0) return;
    openTask(taskId);
    const url = new URL(window.location.href);
    url.searchParams.delete("task");
    window.history.replaceState(null, "", url.toString());
  }, [openTask]);

  const changeTab = useCallback((next: TabKey) => {
    setTaskStack([]);
    setImmersive(false);
    setVisitedTabs((current) => (current.includes(next) ? current : [...current, next]));
    setTab(next);
  }, []);

  // Кнопка виджета «Новая задача»: приходим на главную и открываем форму создания.
  const [quickAddSignal, setQuickAddSignal] = useState(0);
  useEffect(() => {
    if (Platform.OS === "web") return;
    let subscription: { remove(): void } | undefined;
    void import("expo-widgets")
      .then((module) => {
        subscription = module.addUserInteractionListener((event) => {
          if (event.source === "QuickAddTaskWidget") {
            changeTab("home");
            setQuickAddSignal((value) => value + 1);
          }
        });
      })
      .catch(() => undefined);
    return () => subscription?.remove();
  }, [changeTab]);

  const selectedTaskId = taskStack[taskStack.length - 1];

  // Вкладки, которые пользователь уже открывал, остаются в памяти:
  // скрываем их через display:none вместо размонтирования.
  const tabContent = (
    <View style={styles.flex}>
      {visitedTabs.map((key) => (
        <View key={key} style={[styles.flex, key !== tab && styles.hidden]}>
          {key === "home" ? <HomeScreen openTask={openTask} onNavigate={changeTab} liveVersion={liveVersion} quickAddSignal={quickAddSignal} /> : null}
          {key === "tasks" ? <TasksScreen openTask={openTask} onNavigate={changeTab} liveVersion={liveVersion} /> : null}
          {key === "calendar" ? <CalendarScreen openTask={openTask} liveVersion={liveVersion} /> : null}
          {key === "projects" ? (
            <ProjectsScreen openTask={openTask} onImmersiveChange={setImmersive} liveVersion={liveVersion} />
          ) : null}
          {key === "search" ? <SearchScreen openTask={openTask} /> : null}
          {key === "inbox" ? (
            <InboxScreen openTask={openTask} onNavigate={changeTab} onUnreadChange={setUnread} liveVersion={liveVersion} />
          ) : null}
          {key === "settings" ? <SettingsScreen onNavigate={changeTab} /> : null}
        </View>
      ))}
    </View>
  );

  // Аппаратная «назад» (Android): закрываем слои по одному — панель, карточку
  // задачи, активность, затем возвращаемся на главную вкладку. Выход из
  // приложения — только с главной вкладки, как в привычных Android-приложениях.
  useBackHandler(
    useCallback(() => {
      if (drawerOpen) {
        setDrawerOpen(false);
        return true;
      }
      if (taskStack.length > 0) {
        setTaskStack((current) => current.slice(0, -1));
        return true;
      }
      if (activityOpen) {
        setActivityOpen(false);
        return true;
      }
      if (tab !== "home") {
        changeTab("home");
        return true;
      }
      return false;
    }, [drawerOpen, taskStack.length, activityOpen, tab, changeTab]),
  );

  // Детали задачи и активность — оверлеи поверх вкладок: вкладки под ними
  // не размонтируются, поэтому «назад» возвращает ровно на прежний экран.
  const content = (
    <View style={styles.flex}>
      {tabContent}
      {activityOpen ? (
        <View style={[styles.overlay, { backgroundColor: colors.background }]}>
          <ActivityScreen
            onBack={() => setActivityOpen(false)}
            openTask={(taskId) => {
              setActivityOpen(false);
              openTask(taskId);
            }}
          />
        </View>
      ) : null}
      {selectedTaskId ? (
        <View style={[styles.overlay, { backgroundColor: colors.background }]}>
          <TaskDetailScreen
            key={selectedTaskId}
            taskId={selectedTaskId}
            onBack={() => setTaskStack((current) => current.slice(0, -1))}
            openTask={openTask}
          />
        </View>
      ) : null}
    </View>
  );

  return (
    <DrawerProvider onOpen={() => setDrawerOpen(true)}>
      <View style={[styles.flex, isWide && styles.row]}>
        {isWide ? (
          <SideNav
            active={tab}
            onChange={changeTab}
            unread={unread}
            userName={user?.full_name ?? ""}
            roleLabel={user ? roleLabels[user.role] : ""}
          />
        ) : null}
        <View style={styles.flex}>{content}</View>
        {!isWide && !immersive ? <BottomBar active={tab} onChange={changeTab} unread={unread} /> : null}
        <AppDrawer
          visible={drawerOpen}
          onClose={() => setDrawerOpen(false)}
          onNavigate={(next) => {
            setDrawerOpen(false);
            setActivityOpen(false);
            changeTab(next);
          }}
          onOpenActivity={() => {
            setDrawerOpen(false);
            setTaskStack([]);
            setActivityOpen(true);
          }}
        />
        {liveMessage ? (
          <Pressable
            onPress={() => setLiveMessage("")}
            style={[appStyles.banner, { top: insets.top + 12 }, isWide && appStyles.bannerWide]}
          >
            <Feather name="bell" size={16} color={appStyles.bannerText.color} />
            <Text style={appStyles.bannerText} numberOfLines={2}>
              {liveMessage}
            </Text>
          </Pressable>
        ) : null}
      </View>
    </DrawerProvider>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  row: { flexDirection: "row" },
  center: { flex: 1, alignItems: "center", justifyContent: "center" },
  hidden: { display: "none" },
  overlay: {
    position: "absolute",
    left: 0,
    right: 0,
    top: 0,
    bottom: 0,
  },
});

const makeStyles = (colors: Palette) =>
  StyleSheet.create({
    banner: {
      position: "absolute",
      zIndex: 20,
      top: 52,
      left: spacing.md,
      right: spacing.md,
      paddingHorizontal: spacing.md,
      paddingVertical: 14,
      borderRadius: radius.md,
      backgroundColor: colors.strong,
      flexDirection: "row",
      alignItems: "center",
      gap: 10,
    },
    bannerWide: { left: undefined, right: spacing.lg, top: spacing.lg, width: 360 },
    bannerText: { flex: 1, color: colors.onStrong, fontSize: 13, fontFamily: fonts.bold },
  });
