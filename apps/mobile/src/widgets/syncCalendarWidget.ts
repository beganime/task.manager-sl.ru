import type { CalendarItem } from "../types";

export function syncCalendarWidget(_items: CalendarItem[]): void {
  // Platform fallback. Metro selects .native.ts on Android/iOS and .web.ts on web.
}

export function clearCalendarWidget(): void {
  // Platform fallback.
}
