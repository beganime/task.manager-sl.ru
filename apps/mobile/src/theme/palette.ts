export type ColorScheme = "light" | "dark";
export type ThemeMode = ColorScheme | "system";

export interface Palette {
  scheme: ColorScheme;
  /** Сохранено для совместимости компонентов, использующих линейный градиент локально. */
  backgroundGradient: readonly [string, string, string];
  /** Устаревшее поле; фон больше не использует декоративные свечения. */
  glow: readonly [string, string, string];
  background: string;
  surface: string;
  surfaceSolid: string;
  surfaceMuted: string;
  overlay: string;
  border: string;
  text: string;
  textMuted: string;
  textSubtle: string;
  primary: string;
  primaryPressed: string;
  primarySoft: string;
  /** Акцент для текста и иконок: на тёмном фоне он светлее основного. */
  primaryText: string;
  onPrimary: string;
  /** Тёмно-коричневые кнопки и FAB из макета (в тёмной теме — зелёные). */
  strong: string;
  onStrong: string;
  /** Персиковая карточка напоминания. */
  highlight: string;
  highlightText: string;
  dayActive: string;
  onDayActive: string;
  danger: string;
  dangerSoft: string;
  warning: string;
  warningSoft: string;
  success: string;
  successSoft: string;
  info: string;
  infoSoft: string;
  purple: string;
  purpleSoft: string;
  blurTint: "light" | "dark";
  statusBar: "dark-content" | "light-content";
}

export const lightPalette: Palette = {
  scheme: "light",
  backgroundGradient: ["#F7F4F0", "#F7F4F0", "#F7F4F0"],
  glow: ["transparent", "transparent", "transparent"],
  background: "#F7F4F0",
  surface: "#FFFFFF",
  surfaceSolid: "#FFFFFF",
  surfaceMuted: "#EFEAE5",
  overlay: "rgba(35, 26, 21, 0.35)",
  border: "#E2DCD6",
  text: "#231A15",
  textMuted: "#8B7E75",
  textSubtle: "#B3A69C",
  primary: "#F07A2B",
  primaryPressed: "#D9681C",
  primarySoft: "#FFE4D1",
  primaryText: "#D9681C",
  onPrimary: "#FFFFFF",
  strong: "#5A2E12",
  onStrong: "#FFFFFF",
  highlight: "#FFD3B6",
  highlightText: "#3B1F0D",
  dayActive: "#2A2421",
  onDayActive: "#FFFFFF",
  danger: "#D4554F",
  dangerSoft: "rgba(212, 85, 79, 0.12)",
  warning: "#B97A12",
  warningSoft: "rgba(232, 168, 56, 0.16)",
  success: "#3A9466",
  successSoft: "rgba(58, 148, 102, 0.13)",
  info: "#4570B8",
  infoSoft: "rgba(69, 112, 184, 0.12)",
  purple: "#8A5CC7",
  purpleSoft: "rgba(138, 92, 199, 0.13)",
  blurTint: "light",
  statusBar: "dark-content",
};

export const darkPalette: Palette = {
  scheme: "dark",
  backgroundGradient: ["#101713", "#101713", "#101713"],
  glow: ["transparent", "transparent", "transparent"],
  background: "#101713",
  surface: "#18211D",
  surfaceSolid: "#17211D",
  surfaceMuted: "#202B25",
  overlay: "rgba(0, 0, 0, 0.55)",
  border: "#2B3730",
  text: "#ECF2EE",
  textMuted: "#93A39A",
  textSubtle: "#62726A",
  primary: "#2F7D5B",
  primaryPressed: "#276A4D",
  primarySoft: "rgba(47, 125, 91, 0.22)",
  primaryText: "#63C496",
  onPrimary: "#FFFFFF",
  strong: "#2F7D5B",
  onStrong: "#FFFFFF",
  highlight: "#1D3A2D",
  highlightText: "#DDF0E5",
  dayActive: "#2F7D5B",
  onDayActive: "#FFFFFF",
  danger: "#EF7A73",
  dangerSoft: "rgba(239, 122, 115, 0.14)",
  warning: "#E3B25A",
  warningSoft: "rgba(227, 178, 90, 0.14)",
  success: "#63C496",
  successSoft: "rgba(99, 196, 150, 0.14)",
  info: "#7FA7E8",
  infoSoft: "rgba(127, 167, 232, 0.14)",
  purple: "#B793EA",
  purpleSoft: "rgba(183, 147, 234, 0.14)",
  blurTint: "dark",
  statusBar: "light-content",
};

export const spacing = {
  xs: 4,
  sm: 8,
  md: 16,
  lg: 24,
  xl: 32,
} as const;

export const radius = {
  sm: 12,
  md: 18,
  lg: 26,
  pill: 999,
} as const;

/** Manrope подключается по начертаниям: fontWeight с кастомным шрифтом на Android не работает. */
export const fonts = {
  regular: "Manrope_400Regular",
  medium: "Manrope_500Medium",
  semibold: "Manrope_600SemiBold",
  bold: "Manrope_700Bold",
  extrabold: "Manrope_800ExtraBold",
} as const;

/** Добавляет альфа-канал к цвету #RRGGBB. */
export function withAlpha(hex: string, alpha: number): string {
  const match = /^#([0-9a-f]{6})$/i.exec(hex);
  if (!match?.[1]) return hex;
  const value = Math.round(Math.min(1, Math.max(0, alpha)) * 255)
    .toString(16)
    .padStart(2, "0");
  return `#${match[1]}${value}`;
}

/** Цвета компании из /auth/me (organization). */
export interface OrgThemeColors {
  primary_color: string;
  background_color: string;
  surface_color: string;
  text_color: string;
}

function isHexColor(value: string): boolean {
  return /^#[0-9a-f]{6}$/i.test(value);
}

/** Осветляет/затемняет #RRGGBB на долю amount (-1..1). */
function shade(hex: string, amount: number): string {
  const match = /^#([0-9a-f]{6})$/i.exec(hex);
  if (!match?.[1]) return hex;
  const num = parseInt(match[1], 16);
  const apply = (channel: number) => {
    const next = Math.round(channel + (amount > 0 ? (255 - channel) * amount : channel * amount));
    return Math.min(255, Math.max(0, next));
  };
  const r = apply((num >> 16) & 0xff);
  const g = apply((num >> 8) & 0xff);
  const b = apply(num & 0xff);
  return `#${((r << 16) | (g << 8) | b).toString(16).padStart(6, "0")}`;
}

/**
 * Накладывает фирменные цвета компании на базовую палитру.
 * Светлая тема перекрашивается полностью; в тёмной — только акцент,
 * чтобы фирменный светлый фон не ломал ночной режим.
 */
export function applyOrgTheme(base: Palette, org: OrgThemeColors | null | undefined): Palette {
  if (!org) return base;
  const primary = isHexColor(org.primary_color) ? org.primary_color : base.primary;
  const primaryPressed = shade(primary, -0.12);
  const primarySoft = withAlpha(primary, base.scheme === "dark" ? 0.22 : 0.16);
  const primaryText = base.scheme === "dark" ? shade(primary, 0.35) : shade(primary, -0.12);
  if (base.scheme === "dark") {
    return {
      ...base,
      primary,
      primaryPressed,
      primarySoft,
      primaryText,
      strong: primary,
    };
  }
  const background = isHexColor(org.background_color) ? org.background_color : base.background;
  const surface = isHexColor(org.surface_color) ? org.surface_color : base.surface;
  const text = isHexColor(org.text_color) ? org.text_color : base.text;
  return {
    ...base,
    background,
    backgroundGradient: [background, background, background],
    surface,
    surfaceSolid: surface,
    surfaceMuted: shade(background, -0.04),
    text,
    primary,
    primaryPressed,
    primarySoft,
    primaryText,
    strong: shade(primary, -0.55),
    highlight: withAlpha(primary, 0.28),
  };
}
