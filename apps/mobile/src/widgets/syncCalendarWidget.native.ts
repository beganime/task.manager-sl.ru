import { todayKey } from "../lib/dates";
import type { CalendarItem } from "../types";
import CalendarTodayWidget from "./CalendarTodayWidget";

function formatEvent(startsAt: string, title: string): string {
  const time = new Date(startsAt);
  const hh = String(time.getHours()).padStart(2, "0");
  const mm = String(time.getMinutes()).padStart(2, "0");
  return `${hh}:${mm} ${title}`;
}

export function syncCalendarWidget(items: CalendarItem[]): void {
  const today = todayKey();
  const events = items
    .filter((item) => item.day === today)
    .slice(0, 3)
    .map((item) => (item.all_day ? item.title : formatEvent(item.starts_at, item.title)));
  const dateLabel = new Date().toLocaleDateString("ru-RU", { day: "numeric", month: "long" });
  CalendarTodayWidget.updateSnapshot({
    dateLabel,
    events,
    emptyMessage: "На сегодня событий нет",
  });
}

export function clearCalendarWidget(): void {
  CalendarTodayWidget.updateSnapshot({
    dateLabel: "Сегодня",
    events: [],
    emptyMessage: "Войдите в Elite Task",
  });
}
