import { Text, VStack } from "@expo/ui/swift-ui";
import {
  background,
  cornerRadius,
  font,
  foregroundStyle,
  padding,
} from "@expo/ui/swift-ui/modifiers";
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
  const visibleTasks = props.tasks.slice(0, environment.widgetFamily === "systemSmall" ? 1 : 2);

  return (
    <VStack
      alignment="leading"
      spacing={7}
      modifiers={[padding({ all: 14 }), background(backgroundColor), cornerRadius(20)]}
    >
      <Text modifiers={[font({ size: 12, weight: "semibold" }), foregroundStyle(secondaryColor)]}>
        НАГРУЗКА ДНЯ
      </Text>
      <Text modifiers={[font({ size: 28, weight: "black" }), foregroundStyle(accent)]}>
        {props.percent}%
      </Text>
      <Text modifiers={[font({ size: 11, weight: "medium" }), foregroundStyle(secondaryColor)]}>
        {props.planned}
      </Text>
      {visibleTasks.length ? (
        visibleTasks.map((task, index) => (
          <Text
            key={`${index}-${task}`}
            modifiers={[font({ size: 12, weight: "semibold" }), foregroundStyle(titleColor)]}
          >
            {`• ${task}`}
          </Text>
        ))
      ) : (
        <Text modifiers={[font({ size: 12, weight: "medium" }), foregroundStyle(secondaryColor)]}>
          {props.emptyMessage}
        </Text>
      )}
    </VStack>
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
