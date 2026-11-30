import { Feather } from "@expo/vector-icons";
import * as DocumentPicker from "expo-document-picker";
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { Animated, Dimensions, Pressable, StyleSheet, Text, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

import { avatarUrl } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import type { TabKey } from "./BottomBar";
import { Avatar, type IconName } from "./ui";
import { fonts, radius, spacing, useStyles, useTheme, type Palette } from "../theme";
import { canViewTeamActivity, roleLabels } from "../types";

/** Открыть боковую панель можно из любого экрана через этот контекст. */
export const DrawerContext = createContext<{ open: () => void }>({ open: () => undefined });

/** Кнопка-аватар в шапке экрана: открывает боковую панель. */
export function MenuButton({ size = 34 }: { size?: number }) {
  const { open } = useContext(DrawerContext);
  const { token, user, avatarVersion } = useAuth();
  const { colors } = useTheme();
  if (!user) return null;
  const uri = user.has_avatar && token ? avatarUrl(user.id, token, avatarVersion) : null;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel="Меню и настройки"
      onPress={open}
      style={({ pressed }) => [menuStyles.button, { borderColor: colors.border, borderRadius: size / 2 + 3 }, pressed && { opacity: 0.8 }]}
    >
      <Avatar name={user.full_name} size={size} uri={uri} />
    </Pressable>
  );
}

const menuStyles = StyleSheet.create({
  button: { borderWidth: 1.5, borderRadius: 19, padding: 1 },
});

interface DrawerItem {
  icon: IconName;
  label: string;
  danger?: boolean;
  onPress: () => void;
}

export function AppDrawer({
  visible,
  onClose,
  onNavigate,
  onOpenActivity,
}: {
  visible: boolean;
  onClose: () => void;
  onNavigate: (tab: TabKey) => void;
  onOpenActivity: () => void;
}) {
  const { token, user, logout, uploadAvatar, avatarVersion } = useAuth();
  const { colors } = useTheme();
  const styles = useStyles(makeStyles);
  const insets = useSafeAreaInsets();
  const [mounted, setMounted] = useState(visible);
  const [avatarBusy, setAvatarBusy] = useState(false);
  const progress = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    if (visible) setMounted(true);
    Animated.timing(progress, {
      toValue: visible ? 1 : 0,
      duration: visible ? 260 : 200,
      useNativeDriver: true,
    }).start(({ finished }) => {
      if (finished && !visible) setMounted(false);
    });
  }, [progress, visible]);

  if (!mounted || !user) return null;

  const panelWidth = Math.min(320, Dimensions.get("window").width * 0.84);
  const translateX = progress.interpolate({ inputRange: [0, 1], outputRange: [-panelWidth, 0] });
  const overlayOpacity = progress.interpolate({ inputRange: [0, 1], outputRange: [0, 0.45] });

  const pickAvatar = async () => {
    if (avatarBusy) return;
    const result = await DocumentPicker.getDocumentAsync({ type: "image/*", copyToCacheDirectory: true });
    if (result.canceled || !result.assets?.[0]) return;
    const asset = result.assets[0];
    setAvatarBusy(true);
    try {
      await uploadAvatar({
        uri: asset.uri,
        name: asset.name ?? "avatar.jpg",
        mimeType: asset.mimeType ?? "image/jpeg",
        file: asset.file,
      });
    } finally {
      setAvatarBusy(false);
    }
  };

  const items: DrawerItem[] = [
    { icon: "sun", label: "Мой день", onPress: () => onNavigate("home") },
    { icon: "check-circle", label: "Задачи", onPress: () => onNavigate("tasks") },
    { icon: "grid", label: "Проекты", onPress: () => onNavigate("projects") },
    { icon: "bell", label: "Входящие", onPress: () => onNavigate("inbox") },
  ];
  if (canViewTeamActivity(user.role)) {
    items.push({ icon: "activity", label: "Активность команды", onPress: onOpenActivity });
  }
  items.push({ icon: "settings", label: "Настройки", onPress: () => onNavigate("settings") });
  items.push({ icon: "log-out", label: "Выйти", danger: true, onPress: () => void logout() });

  const uri = user.has_avatar && token ? avatarUrl(user.id, token, avatarVersion) : null;

  return (
    <View style={StyleSheet.absoluteFill} pointerEvents="box-none">
      <Animated.View style={[styles.overlay, { opacity: overlayOpacity }]}>
        <Pressable style={StyleSheet.absoluteFill} onPress={onClose} accessibilityLabel="Закрыть меню" />
      </Animated.View>
      <Animated.View
        style={[
          styles.panel,
          { width: panelWidth, paddingTop: insets.top + spacing.md, paddingBottom: insets.bottom + spacing.md, transform: [{ translateX }] },
        ]}
      >
        <View style={styles.profile}>
          <Pressable onPress={() => void pickAvatar()} accessibilityLabel="Сменить аватарку">
            <Avatar name={user.full_name} size={56} uri={uri} />
            <View style={styles.cameraBadge}>
              <Feather name={avatarBusy ? "loader" : "camera"} size={11} color={colors.onPrimary} />
            </View>
          </Pressable>
          <Text style={styles.name} numberOfLines={1}>{user.full_name}</Text>
          <Text style={styles.role}>{roleLabels[user.role]}</Text>
        </View>
        <View style={styles.items}>
          {items.map((item) => (
            <Pressable
              key={item.label}
              accessibilityRole="button"
              onPress={() => {
                onClose();
                item.onPress();
              }}
              style={({ pressed }) => [styles.item, pressed && styles.itemPressed]}
            >
              <Feather name={item.icon} size={18} color={item.danger ? colors.danger : colors.textMuted} />
              <Text style={[styles.itemLabel, item.danger && { color: colors.danger }]}>{item.label}</Text>
            </Pressable>
          ))}
        </View>
        <Text style={styles.version}>Elite Task</Text>
      </Animated.View>
    </View>
  );
}

export function DrawerProvider({ children, onOpen }: { children: ReactNode; onOpen: () => void }) {
  return <DrawerContext.Provider value={{ open: onOpen }}>{children}</DrawerContext.Provider>;
}

const makeStyles = (colors: Palette) =>
  StyleSheet.create({
    overlay: {
      position: "absolute",
      left: 0,
      right: 0,
      top: 0,
      bottom: 0,
      backgroundColor: "#000000",
    },
    panel: {
      position: "absolute",
      left: 0,
      top: 0,
      bottom: 0,
      backgroundColor: colors.surfaceSolid,
      borderRightWidth: 1,
      borderRightColor: colors.border,
      paddingHorizontal: spacing.md,
      zIndex: 30,
      elevation: 16,
    },
    profile: { alignItems: "center", gap: 6, paddingVertical: spacing.lg },
    cameraBadge: {
      position: "absolute",
      right: -2,
      bottom: -2,
      width: 20,
      height: 20,
      borderRadius: 10,
      alignItems: "center",
      justifyContent: "center",
      backgroundColor: colors.primary,
      borderWidth: 2,
      borderColor: colors.surfaceSolid,
    },
    name: { color: colors.text, fontSize: 17, fontFamily: fonts.extrabold },
    role: { color: colors.textMuted, fontSize: 12, fontFamily: fonts.medium },
    items: { gap: 2, flex: 1 },
    item: { flexDirection: "row", alignItems: "center", gap: 14, paddingVertical: 13, paddingHorizontal: 12, borderRadius: radius.md },
    itemPressed: { backgroundColor: colors.surfaceMuted },
    itemLabel: { color: colors.text, fontSize: 15, fontFamily: fonts.semibold },
    version: { color: colors.textSubtle, fontSize: 11, fontFamily: fonts.medium, textAlign: "center" },
  });
