import type { Dashboard } from "../types";

export function syncDayWidget(_dashboard: Dashboard): void {
  // Platform fallback. Metro selects .native.ts on Android/iOS and .web.ts on web.
}

export function clearDayWidget(): void {
  // Platform fallback.
}
