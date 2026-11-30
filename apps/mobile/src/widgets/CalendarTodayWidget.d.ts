import type { Widget } from "expo-widgets";

export interface CalendarTodayWidgetProps {
  dateLabel: string;
  events: string[];
  emptyMessage: string;
}

declare const widget: Widget<CalendarTodayWidgetProps>;
export default widget;
