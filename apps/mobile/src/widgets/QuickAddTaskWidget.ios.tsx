import { Button, Text, VStack } from "@expo/ui/swift-ui";
import {
  background,
  cornerRadius,
  font,
  foregroundStyle,
  padding,
} from "@expo/ui/swift-ui/modifiers";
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
    <VStack
      alignment="leading"
      spacing={8}
      modifiers={[padding({ all: 14 }), background(backgroundColor), cornerRadius(20)]}
    >
      <Text modifiers={[font({ size: 26, weight: "black" }), foregroundStyle(accent)]}>＋</Text>
      <Button
        label={props.title}
        onPress={() => {
          // Нажатие приходит в приложение событием onExpoWidgetsUserInteraction.
        }}
      />
      <Text modifiers={[font({ size: 11, weight: "medium" }), foregroundStyle(secondaryColor)]}>
        {props.subtitle}
      </Text>
    </VStack>
  );
};

export default createWidget<QuickAddTaskWidgetProps>(
  "QuickAddTaskWidget",
  QuickAddTaskWidgetView,
  {
    title: "Новая задача",
    subtitle: "Откроется форма создания задачи",
  },
);
