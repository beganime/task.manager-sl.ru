import type { Widget } from "expo-widgets";

export interface DayWorkloadWidgetProps {
  percent: number;
  planned: string;
  tasks: string[];
  emptyMessage: string;
}

declare const widget: Widget<DayWorkloadWidgetProps>;
export default widget;
