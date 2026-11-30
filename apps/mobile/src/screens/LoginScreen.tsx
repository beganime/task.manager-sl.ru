import { Feather } from "@expo/vector-icons";
import { useState } from "react";
import { Linking, Pressable, StyleSheet, Text, TextInput, View } from "react-native";

import { useAuth } from "../auth/AuthContext";
import { AuthLayout } from "../components/AuthLayout";
import { ErrorText, Field, PrimaryButton } from "../components/ui";
import { fonts, radius, spacing, useStyles, useTheme, type Palette } from "../theme";

const SITE_URL = "https://task.manager-sl.ru";

export function LoginScreen() {
  const { login } = useAuth();
  const { colors } = useTheme();
  const styles = useStyles(makeStyles);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [passwordVisible, setPasswordVisible] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const submit = async () => {
    if (!email.trim() || !password) return;
    setLoading(true);
    setError("");
    try {
      await login(email.trim(), password);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Не удалось войти");
      setLoading(false);
    }
  };

  return (
    <AuthLayout title="С возвращением" subtitle="Войдите, чтобы продолжить свой день">
      <Field
        label="Почта"
        value={email}
        onChangeText={setEmail}
        placeholder="name@example.ru"
        autoCapitalize="none"
        autoComplete="email"
        keyboardType="email-address"
        textContentType="emailAddress"
      />
      <View>
        <Text style={styles.passwordLabel}>Пароль</Text>
        <View style={styles.passwordWrap}>
          <TextInput
            value={password}
            onChangeText={setPassword}
            placeholder="Не менее 8 символов"
            placeholderTextColor={colors.textSubtle}
            secureTextEntry={!passwordVisible}
            autoComplete="password"
            textContentType="password"
            onSubmitEditing={() => void submit()}
            style={styles.passwordInput}
          />
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={passwordVisible ? "Скрыть пароль" : "Показать пароль"}
            onPress={() => setPasswordVisible((value) => !value)}
            style={({ pressed }) => [styles.eye, pressed && { opacity: 0.7 }]}
          >
            <Feather name={passwordVisible ? "eye-off" : "eye"} size={18} color={colors.textMuted} />
          </Pressable>
        </View>
      </View>
      {error ? <ErrorText>{error}</ErrorText> : null}
      <PrimaryButton title="Войти" icon="log-in" onPress={() => void submit()} loading={loading} disabled={!email.trim() || !password} />

      <View style={styles.notice}>
        <Text style={styles.noticeTitle}>Корпоративный доступ</Text>
        <Text style={styles.noticeText}>
          Аккаунты создаёт администратор компании. Для восстановления доступа обратитесь к руководителю.
        </Text>
      </View>

      <View style={styles.invite}>
        <View style={styles.inviteIcon}>
          <Feather name="compass" size={18} color={colors.primaryText} />
        </View>
        <View style={styles.inviteBody}>
          <Text style={styles.inviteTitle}>Случайно скачали приложение?</Text>
          <Text style={styles.noticeText}>
            Elite Task — корпоративная система. Если вы или ваша компания ещё не зарегистрированы
            в системе, напишите нам — подключим и покажем, как всё работает.
          </Text>
          <Pressable
            accessibilityRole="link"
            onPress={() => void Linking.openURL(SITE_URL)}
            style={({ pressed }) => [styles.linkRow, pressed && { opacity: 0.7 }]}
          >
            <Feather name="external-link" size={14} color={colors.primaryText} />
            <Text style={styles.linkText}>task.manager-sl.ru — оставить заявку</Text>
          </Pressable>
        </View>
      </View>
    </AuthLayout>
  );
}

const makeStyles = (colors: Palette) =>
  StyleSheet.create({
    notice: { marginTop: spacing.sm, paddingVertical: 12, borderTopWidth: 1, borderTopColor: colors.border, gap: 4 },
    noticeTitle: { color: colors.text, fontSize: 13, fontFamily: fonts.bold },
    noticeText: { color: colors.textMuted, fontSize: 12, lineHeight: 18, fontFamily: fonts.medium },
    passwordLabel: { color: colors.text, fontSize: 13, fontFamily: fonts.bold, marginBottom: 6 },
    passwordWrap: { position: "relative", justifyContent: "center" },
    passwordInput: {
      borderWidth: 1,
      borderColor: colors.border,
      borderRadius: radius.md,
      backgroundColor: colors.surface,
      color: colors.text,
      paddingHorizontal: 14,
      paddingRight: 48,
      paddingVertical: 13,
      fontSize: 15,
      fontFamily: fonts.medium,
    },
    eye: {
      position: "absolute",
      right: 6,
      width: 38,
      height: 38,
      borderRadius: radius.md,
      alignItems: "center",
      justifyContent: "center",
    },
    invite: {
      marginTop: spacing.sm,
      flexDirection: "row",
      gap: 12,
      padding: 14,
      borderRadius: radius.lg,
      backgroundColor: colors.primarySoft,
      borderWidth: 1,
      borderColor: colors.border,
    },
    inviteIcon: {
      width: 36,
      height: 36,
      borderRadius: 12,
      alignItems: "center",
      justifyContent: "center",
      backgroundColor: colors.surface,
    },
    inviteBody: { flex: 1, gap: 4 },
    inviteTitle: { color: colors.text, fontSize: 13, fontFamily: fonts.bold },
    linkRow: { flexDirection: "row", alignItems: "center", gap: 6, marginTop: 4 },
    linkText: { color: colors.primaryText, fontSize: 13, fontFamily: fonts.bold },
  });
