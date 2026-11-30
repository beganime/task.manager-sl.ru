import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { AppState } from "react-native";

import { api, setUnauthorizedHandler } from "../api/client";
import { deviceTimeZone } from "../lib/dates";
import { deleteSecret, getSecret, setSecret } from "../lib/storage";
import { registerDevicePushToken, unregisterDevicePushToken } from "../notifications/pushToken";
import type { Me, MeUpdate, TokenResponse } from "../types";
import { clearCalendarWidget } from "../widgets/syncCalendarWidget";
import { clearDayWidget } from "../widgets/syncDayWidget";

const TOKEN_KEY = "elite-task-token";
const REFRESH_TOKEN_KEY = "elite-task-refresh-token";

interface AuthState {
  token: string | null;
  user: Me | null;
  initializing: boolean;
  /** Меняется после смены аватарки — сбрасывает кэш изображений. */
  avatarVersion: number;
  login: (email: string, password: string) => Promise<void>;
  register: (fullName: string, email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  updateProfile: (payload: MeUpdate) => Promise<Me>;
  uploadAvatar: (file: { uri: string; name: string; mimeType: string; file?: File }) => Promise<void>;
  changePassword: (currentPassword: string, newPassword: string) => Promise<void>;
  logoutEverywhere: () => Promise<void>;
  deleteAccount: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<Me | null>(null);
  const [initializing, setInitializing] = useState(true);
  const [avatarVersion, setAvatarVersion] = useState(0);
  const refreshPromise = useRef<Promise<string | null> | null>(null);

  const clearSession = useCallback(async () => {
    await Promise.all([deleteSecret(TOKEN_KEY), deleteSecret(REFRESH_TOKEN_KEY)]);
    clearDayWidget();
    clearCalendarWidget();
    setToken(null);
    setUser(null);
  }, []);

  /** Часовой пояс берём с устройства: если пользователь переехал, сервер узнает об этом при входе. */
  const syncTimezone = useCallback(async (sessionToken: string, current: Me): Promise<Me> => {
    const zone = deviceTimeZone();
    if (current.timezone === zone) return current;
    try {
      return await api.updateMe(sessionToken, { timezone: zone });
    } catch {
      return current;
    }
  }, []);

  const applySession = useCallback(async (response: TokenResponse) => {
    await Promise.all([
      setSecret(TOKEN_KEY, response.access_token),
      setSecret(REFRESH_TOKEN_KEY, response.refresh_token),
    ]);
    setToken(response.access_token);
    setUser(response.user);
    void registerDevicePushToken(response.access_token).catch(() => undefined);
  }, []);

  const refreshAccess = useCallback(async (failedToken: string): Promise<string | null> => {
    const storedAccess = await getSecret(TOKEN_KEY);
    if (storedAccess && storedAccess !== failedToken) return storedAccess;
    if (refreshPromise.current) return refreshPromise.current;

    const pending = (async () => {
      const storedRefresh = await getSecret(REFRESH_TOKEN_KEY);
      if (!storedRefresh) {
        await clearSession();
        return null;
      }
      try {
        const response = await api.refreshSession(storedRefresh);
        await applySession(response);
        return response.access_token;
      } catch {
        await clearSession();
        return null;
      }
    })();
    refreshPromise.current = pending;
    try {
      return await pending;
    } finally {
      refreshPromise.current = null;
    }
  }, [applySession, clearSession]);

  useEffect(() => {
    setUnauthorizedHandler(refreshAccess);
    return () => setUnauthorizedHandler(null);
  }, [refreshAccess]);

  useEffect(() => {
    void (async () => {
      const savedToken = await getSecret(TOKEN_KEY);
      if (!savedToken) {
        setInitializing(false);
        return;
      }
      try {
        const currentUser = await api.me(savedToken);
        const activeToken = (await getSecret(TOKEN_KEY)) ?? savedToken;
        const savedRefresh = await getSecret(REFRESH_TOKEN_KEY);
        if (!savedRefresh) {
          await applySession(await api.extendSession(activeToken));
        } else {
          setToken(activeToken);
          setUser(await syncTimezone(activeToken, currentUser));
          void registerDevicePushToken(activeToken).catch(() => undefined);
        }
      } catch {
        // Access-токен мог истечь, пока приложение было закрыто:
        // пробуем обновить сессию по refresh-токену вместо выхода.
        const refreshed = await refreshAccess(savedToken);
        if (refreshed) {
          try {
            const currentUser = await api.me(refreshed);
            setUser(await syncTimezone(refreshed, currentUser));
          } catch {
            // Сессия уже восстановлена в refreshAccess — просто без смены часового пояса.
          }
        }
      } finally {
        setInitializing(false);
      }
    })();
  }, [applySession, clearSession, refreshAccess, syncTimezone]);

  useEffect(() => {
    if (!token) return;
    void registerDevicePushToken(token).catch(() => undefined);
    const subscription = AppState.addEventListener("change", (state) => {
      if (state === "active") void registerDevicePushToken(token).catch(() => undefined);
    });
    return () => subscription.remove();
  }, [token]);

  const login = useCallback(
    async (email: string, password: string) => {
      await applySession(await api.login(email, password, deviceTimeZone()));
    },
    [applySession],
  );

  const register = useCallback(
    async (fullName: string, email: string, password: string) => {
      await applySession(await api.register({ full_name: fullName, email, password, timezone: deviceTimeZone() }));
    },
    [applySession],
  );

  const updateProfile = useCallback(
    async (payload: MeUpdate) => {
      if (!token) throw new Error("Нет активной сессии");
      const updated = await api.updateMe(token, payload);
      setUser(updated);
      return updated;
    },
    [token],
  );

  const uploadAvatar = useCallback(
    async (file: { uri: string; name: string; mimeType: string; file?: File }) => {
      if (!token) throw new Error("Нет активной сессии");
      setUser(await api.uploadAvatar(token, file));
      setAvatarVersion((value) => value + 1);
    },
    [token],
  );

  const changePassword = useCallback(
    async (currentPassword: string, newPassword: string) => {
      if (!token) throw new Error("Нет активной сессии");
      // Сервер отзывает все старые токены и выдаёт новый — сохраняем его.
      await applySession(await api.changePassword(token, currentPassword, newPassword));
    },
    [applySession, token],
  );

  const logoutEverywhere = useCallback(async () => {
    if (token) await api.logoutAll(token).catch(() => undefined);
    await clearSession();
  }, [clearSession, token]);

  const logout = useCallback(async () => {
    if (token) await unregisterDevicePushToken(token).catch(() => undefined);
    await clearSession();
  }, [clearSession, token]);

  const deleteAccount = useCallback(async () => {
    if (!token) throw new Error("Нет активной сессии");
    await api.deleteAccount(token);
    await clearSession();
  }, [clearSession, token]);

  const value = useMemo<AuthState>(
    () => ({
      token,
      user,
      initializing,
      avatarVersion,
      login,
      register,
      logout,
      updateProfile,
      uploadAvatar,
      changePassword,
      logoutEverywhere,
      deleteAccount,
    }),
    [token, user, initializing, avatarVersion, login, register, logout, updateProfile, uploadAvatar, changePassword, logoutEverywhere, deleteAccount],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}
