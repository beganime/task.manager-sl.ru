import type { Dashboard } from "../types";

export function syncDayWidget(_dashboard: Dashboard): void {
  // Home screen widgets are available only in native builds.
}

export function clearDayWidget(): void {
  // No-op on web.
}
