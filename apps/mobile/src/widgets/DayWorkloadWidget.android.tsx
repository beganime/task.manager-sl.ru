import { Column, Text } from "@expo/ui/jetpack-compose";
import { background, cornerRadius, fillMaxWidth, paddingAll } from "@expo/ui/jetpack-compose/modifiers";
import { createWidget, type WidgetEnvironment } from "expo-widgets";

export interface DayWorkloadWidgetProps {
  percent: number;
  planned: string;
  tasks: string[];
  emptyMessage: string;
}

const DayWorkloadWidgetView = (
  props: DayWorkloadWidgetProps,
  environment: WidgetEnvironment,
) => {
  "widget";
  const dark = environment.colorScheme === "dark";
  const accent = dark ? "#2F7D5B" : "#F07A2B";
  const backgroundColor = dark ? "#14231D" : "#FFF7F1";
  const titleColor = dark ? "#F5FAF7" : "#2D211B";
  const secondaryColor = dark ? "#B9CBC2" : "#765F53";
  const visibleTasks = props.tasks.slice(0, 2);

  return (
    <Column
      modifiers={[fillMaxWidth(), paddingAll(14), background(backgroundColor), cornerRadius(20)]}
      verticalArrangement={{ spacedBy: 5 }}
    >
      <Text color={secondaryColor} style={{ fontSize: 11, fontWeight: "700" }}>НАГРУЗКА ДНЯ</Text>
      <Text color={accent} style={{ fontSize: 28, fontWeight: "900" }}>{props.percent}%</Text>
      <Text color={secondaryColor} style={{ fontSize: 11, fontWeight: "500" }}>{props.planned}</Text>
      {visibleTasks.length ? (
        visibleTasks.map((task, index) => (
          <Text key={`${index}-${task}`} color={titleColor} maxLines={1} overflow="ellipsis" style={{ fontSize: 12, fontWeight: "700" }}>
            {`• ${task}`}
          </Text>
        ))
      ) : (
        <Text color={secondaryColor} style={{ fontSize: 12, fontWeight: "500" }}>{props.emptyMessage}</Text>
      )}
    </Column>
  );
};

export default createWidget<DayWorkloadWidgetProps>(
  "DayWorkloadWidget",
  DayWorkloadWidgetView,
  {
    percent: 0,
    planned: "Откройте Elite Task для обновления",
    tasks: [],
    emptyMessage: "Нет данных о задачах",
  },
);
