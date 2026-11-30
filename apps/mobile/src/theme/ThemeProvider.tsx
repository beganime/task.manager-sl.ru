import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useColorScheme } from "react-native";

import { getPreference, setPreference } from "../lib/storage";
import {
  applyOrgTheme,
  darkPalette,
  lightPalette,
  type ColorScheme,
  type OrgThemeColors,
  type Palette,
  type ThemeMode,
} from "./palette";

const THEME_KEY = "elite-task-theme";

interface ThemeState {
  mode: ThemeMode;
  scheme: ColorScheme;
  colors: Palette;
  setMode: (mode: ThemeMode) => void;
  /** Фирменные цвета компании из профиля; null — базовая палитра. */
  setOrgTheme: (org: OrgThemeColors | null) => void;
}

const ThemeContext = createContext<ThemeState | null>(null);

function isThemeMode(value: string | null): value is ThemeMode {
  return value === "light" || value === "dark" || value === "system";
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const systemScheme = useColorScheme();
  const [mode, setModeState] = useState<ThemeMode>("system");
  const [orgTheme, setOrgThemeState] = useState<OrgThemeColors | null>(null);

  useEffect(() => {
    void getPreference(THEME_KEY).then((saved) => {
      if (isThemeMode(saved)) setModeState(saved);
    });
  }, []);

  const setMode = useCallback((next: ThemeMode) => {
    setModeState(next);
    void setPreference(THEME_KEY, next);
  }, []);

  const setOrgTheme = useCallback((org: OrgThemeColors | null) => {
    setOrgThemeState((current) => {
      if (current === org) return current;
      if (
        current &&
        org &&
        current.primary_color === org.primary_color &&
        current.background_color === org.background_color &&
        current.surface_color === org.surface_color &&
        current.text_color === org.text_color
      ) {
        return current;
      }
      return org;
    });
  }, []);

  const scheme: ColorScheme = mode === "system" ? (systemScheme === "dark" ? "dark" : "light") : mode;
  const value = useMemo<ThemeState>(() => {
    const base = scheme === "dark" ? darkPalette : lightPalette;
    return { mode, scheme, colors: applyOrgTheme(base, orgTheme), setMode, setOrgTheme };
  }, [mode, scheme, orgTheme, setMode, setOrgTheme]);
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeState {
  const value = useContext(ThemeContext);
  if (!value) throw new Error("useTheme must be used inside ThemeProvider");
  return value;
}

/**
 * Стили зависят от палитры, поэтому каждый файл описывает фабрику
 * `(colors) => StyleSheet.create(...)`, а хук пересоздаёт стили только при смене темы.
 */
export function useStyles<T>(factory: (colors: Palette) => T): T {
  const { colors } = useTheme();
  return useMemo(() => factory(colors), [colors, factory]);
}
