import { Column, Text } from "@expo/ui/jetpack-compose";
import { background, cornerRadius, fillMaxWidth, paddingAll } from "@expo/ui/jetpack-compose/modifiers";
import { createWidget, type WidgetEnvironment } from "expo-widgets";

export interface QuickAddTaskWidgetProps {
  title: string;
  subtitle: string;
}

const QuickAddTaskWidgetView = (
  props: QuickAddTaskWidgetProps,
  environment: WidgetEnvironment,
) => {
  "widget";
  const dark = environment.colorScheme === "dark";
  const accent = dark ? "#2F7D5B" : "#F07A2B";
  const backgroundColor = dark ? "#14231D" : "#FFF7F1";
  const secondaryColor = dark ? "#B9CBC2" : "#765F53";

  return (
    <Column
      modifiers={[fillMaxWidth(), paddingAll(14), background(backgroundColor), cornerRadius(20)]}
      verticalArrangement={{ spacedBy: 6 }}
    >
      <Text color={accent} style={{ fontSize: 30, fontWeight: "900" }}>＋</Text>
      <Text color={accent} style={{ fontSize: 15, fontWeight: "900" }}>{props.title}</Text>
      <Text color={secondaryColor} style={{ fontSize: 11, fontWeight: "500" }}>{props.subtitle}</Text>
    </Column>
  );
};

export default createWidget<QuickAddTaskWidgetProps>(
  "QuickAddTaskWidget",
  QuickAddTaskWidgetView,
  {
    title: "Новая задача",
    subtitle: "Откройте Elite Task и нажмите «+» на главной",
  },
);
