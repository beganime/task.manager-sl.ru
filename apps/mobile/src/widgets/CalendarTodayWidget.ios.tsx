import { Text, VStack } from "@expo/ui/swift-ui";
import {
  background,
  cornerRadius,
  font,
  foregroundStyle,
  padding,
} from "@expo/ui/swift-ui/modifiers";
import { createWidget, type WidgetEnvironment } from "expo-widgets";

export interface CalendarTodayWidgetProps {
  dateLabel: string;
  events: string[];
  emptyMessage: string;
}

const CalendarTodayWidgetView = (
  props: CalendarTodayWidgetProps,
  environment: WidgetEnvironment,
) => {
  "widget";
  const dark = environment.colorScheme === "dark";
  const accent = dark ? "#2F7D5B" : "#F07A2B";
  const backgroundColor = dark ? "#14231D" : "#FFF7F1";
  const titleColor = dark ? "#F5FAF7" : "#2D211B";
  const secondaryColor = dark ? "#B9CBC2" : "#765F53";
  const visibleEvents = props.events.slice(0, environment.widgetFamily === "systemSmall" ? 2 : 3);

  return (
    <VStack
      alignment="leading"
      spacing={6}
      modifiers={[padding({ all: 14 }), background(backgroundColor), cornerRadius(20)]}
    >
      <Text modifiers={[font({ size: 12, weight: "semibold" }), foregroundStyle(secondaryColor)]}>
        КАЛЕНДАРЬ
      </Text>
      <Text modifiers={[font({ size: 18, weight: "black" }), foregroundStyle(accent)]}>
        {props.dateLabel}
      </Text>
      {visibleEvents.length ? (
        visibleEvents.map((event, index) => (
          <Text
            key={`${index}-${event}`}
            modifiers={[font({ size: 12, weight: "semibold" }), foregroundStyle(titleColor)]}
          >
            {`• ${event}`}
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

export default createWidget<CalendarTodayWidgetProps>(
  "CalendarTodayWidget",
  CalendarTodayWidgetView,
  {
    dateLabel: "Сегодня",
    events: [],
    emptyMessage: "На сегодня событий нет",
  },
);
