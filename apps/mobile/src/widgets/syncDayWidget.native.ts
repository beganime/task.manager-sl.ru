import { minutesLabel } from "../lib/dates";
import type { Dashboard } from "../types";
import DayWorkloadWidget from "./DayWorkloadWidget";

export function syncDayWidget(dashboard: Dashboard): void {
  const workload = dashboard.workload;
  DayWorkloadWidget.updateSnapshot({
    percent: workload?.percent ?? 0,
    planned: workload
      ? `${minutesLabel(workload.planned_minutes)} из ${minutesLabel(workload.free_minutes)}`
      : "Нет данных о нагрузке",
    tasks: dashboard.priorities.slice(0, 2).map((task) => task.title),
    emptyMessage: "Приоритетных задач нет",
  });
}

export function clearDayWidget(): void {
  DayWorkloadWidget.updateSnapshot({
    percent: 0,
    planned: "Войдите в Elite Task",
    tasks: [],
    emptyMessage: "Данные скрыты после выхода",
  });
}
