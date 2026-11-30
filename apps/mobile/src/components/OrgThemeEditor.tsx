import { useState } from "react";
import { StyleSheet, Text, View } from "react-native";

import { api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { fonts, radius, spacing, useStyles, useTheme, type Palette } from "../theme";
import { ErrorText, Field, GlassCard, PrimaryButton } from "./ui";

const HEX_RE = /^#[0-9a-fA-F]{6}$/;

const COLOR_FIELDS = [
  { key: "primary_color", label: "Акцентный цвет (кнопки, ссылки)" },
  { key: "background_color", label: "Фон приложения" },
  { key: "surface_color", label: "Фон карточек" },
  { key: "text_color", label: "Основной текст" },
] as const;

type ColorKey = (typeof COLOR_FIELDS)[number]["key"];

/**
 * Редактор фирменных цветов компании. Доступен руководителю и администратору:
 * цвета применяются у всех сотрудников компании при следующем входе.
 */
export function OrgThemeEditor() {
  const { token, user } = useAuth();
  const { setOrgTheme } = useTheme();
  const styles = useStyles(makeStyles);
  const organization = user?.organization;
  const [values, setValues] = useState<Record<ColorKey, string>>({
    primary_color: organization?.primary_color ?? "",
    background_color: organization?.background_color ?? "",
    surface_color: organization?.surface_color ?? "",
    text_color: organization?.text_color ?? "",
  });
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  if (!organization) return null;

  const save = async () => {
    if (!token || saving) return;
    for (const field of COLOR_FIELDS) {
      if (!HEX_RE.test(values[field.key])) {
        setError(`Поле «${field.label}»: нужен HEX-цвет вида #F07A2B`);
        return;
      }
    }
    setSaving(true);
    setError("");
    setMessage("");
    try {
      const updated = await api.updateOrganization(token, organization.id, values);
      setOrgTheme({
        primary_color: updated.primary_color,
        background_color: updated.background_color,
        surface_color: updated.surface_color,
        text_color: updated.text_color,
      });
      setMessage("Цвета сохранены и применены. У сотрудников они обновятся при следующем входе.");
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Не удалось сохранить цвета");
    } finally {
      setSaving(false);
    }
  };

  return (
    <GlassCard style={{ marginHorizontal: 0 }}>
      <View style={styles.body}>
        <Text style={styles.title}>Цвета компании «{organization.name}»</Text>
        <Text style={styles.hint}>
          Фирменная палитра в формате HEX (#RRGGBB). Применяется сразу у вас и подтягивается
          сотрудникам при входе. В тёмной теме меняется только акцентный цвет.
        </Text>
        {COLOR_FIELDS.map((field) => (
          <View key={field.key} style={styles.colorRow}>
            <View style={[styles.preview, { backgroundColor: HEX_RE.test(values[field.key]) ? values[field.key] : "#CCCCCC" }]} />
            <View style={styles.colorField}>
              <Field
                label={field.label}
                value={values[field.key]}
                onChangeText={(next) => setValues((current) => ({ ...current, [field.key]: next }))}
                placeholder="#F07A2B"
                autoCapitalize="characters"
              />
            </View>
          </View>
        ))}
        {error ? <ErrorText>{error}</ErrorText> : null}
        {message ? <Text style={styles.success}>{message}</Text> : null}
        <PrimaryButton title={saving ? "Сохраняю…" : "Сохранить цвета"} disabled={saving} onPress={() => void save()} />
      </View>
    </GlassCard>
  );
}

const makeStyles = (colors: Palette) =>
  StyleSheet.create({
    body: { padding: spacing.lg, gap: spacing.md },
    title: { fontFamily: fonts.bold, fontSize: 15, color: colors.text },
    hint: { fontFamily: fonts.regular, fontSize: 12, lineHeight: 17, color: colors.textMuted },
    colorRow: { flexDirection: "row", alignItems: "center", gap: spacing.sm },
    preview: {
      width: 34,
      height: 34,
      borderRadius: radius.sm,
      borderWidth: 1,
      borderColor: colors.border,
      marginTop: 18,
    },
    colorField: { flex: 1 },
    success: { fontFamily: fonts.semibold, fontSize: 12, color: colors.success },
  });
