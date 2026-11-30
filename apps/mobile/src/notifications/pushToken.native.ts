import Constants from "expo-constants";
import * as Notifications from "expo-notifications";
import { Platform } from "react-native";

import { api } from "../api/client";
import { getPreference, setPreference } from "../lib/storage";

const CHANNEL_ID = "elite-task";
const PUSH_TOKEN_KEY = "elite-task-expo-push-token";

async function configureAndroidChannel(): Promise<void> {
  if (Platform.OS !== "android") return;
  await Notifications.setNotificationChannelAsync(CHANNEL_ID, {
    name: "Elite Task",
    description: "Новые задачи, сроки, комментарии и рабочие события",
    importance: Notifications.AndroidImportance.HIGH,
    vibrationPattern: [0, 250, 150, 250],
    sound: "default",
  });
}

async function expoPushToken(): Promise<string | null> {
  if (Platform.OS !== "ios" && Platform.OS !== "android") return null;
  await configureAndroidChannel();
  const current = await Notifications.getPermissionsAsync();
  const permission = current.granted
    ? current
    : current.canAskAgain
      ? await Notifications.requestPermissionsAsync()
      : current;
  if (!permission.granted) return null;
  const projectId = Constants.easConfig?.projectId ?? Constants.expoConfig?.extra?.eas?.projectId;
  if (!projectId) return null;
  return (await Notifications.getExpoPushTokenAsync({ projectId })).data;
}

export async function registerDevicePushToken(sessionToken: string): Promise<void> {
  const token = await expoPushToken();
  if (!token || (Platform.OS !== "ios" && Platform.OS !== "android")) return;
  await setPreference(PUSH_TOKEN_KEY, token);
  let lastError: unknown;
  for (let attempt = 0; attempt < 3; attempt += 1) {
    try {
      await api.registerPushToken(sessionToken, token, Platform.OS);
      return;
    } catch (caught) {
      lastError = caught;
      if (attempt < 2) await new Promise((resolve) => setTimeout(resolve, 800 * (attempt + 1)));
    }
  }
  throw lastError;
}

export async function unregisterDevicePushToken(sessionToken: string): Promise<void> {
  const token = await getPreference(PUSH_TOKEN_KEY);
  if (!token || (Platform.OS !== "ios" && Platform.OS !== "android")) return;
  await api.unregisterPushToken(sessionToken, token, Platform.OS);
}
