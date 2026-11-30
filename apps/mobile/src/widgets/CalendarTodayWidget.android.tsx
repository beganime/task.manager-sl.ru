import { Column, Text } from "@expo/ui/jetpack-compose";
import { background, cornerRadius, fillMaxWidth, paddingAll } from "@expo/ui/jetpack-compose/modifiers";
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
  const visibleEvents = props.events.slice(0, 3);

  return (
    <Column
      modifiers={[fillMaxWidth(), paddingAll(14), background(backgroundColor), cornerRadius(20)]}
      verticalArrangement={{ spacedBy: 5 }}
    >
      <Text color={secondaryColor} style={{ fontSize: 11, fontWeight: "700" }}>КАЛЕНДАРЬ</Text>
      <Text color={accent} style={{ fontSize: 18, fontWeight: "900" }}>{props.dateLabel}</Text>
      {visibleEvents.length ? (
        visibleEvents.map((event, index) => (
          <Text key={`${index}-${event}`} color={titleColor} maxLines={1} overflow="ellipsis" style={{ fontSize: 12, fontWeight: "700" }}>
            {`• ${event}`}
          </Text>
        ))
      ) : (
        <Text color={secondaryColor} style={{ fontSize: 12, fontWeight: "500" }}>{props.emptyMessage}</Text>
      )}
    </Column>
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
