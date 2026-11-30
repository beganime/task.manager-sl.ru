import type { Widget } from "expo-widgets";

export interface QuickAddTaskWidgetProps {
  title: string;
  subtitle: string;
}

declare const widget: Widget<QuickAddTaskWidgetProps>;
export default widget;
