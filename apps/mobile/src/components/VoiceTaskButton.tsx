import { Feather } from "@expo/vector-icons";
import {
  ExpoSpeechRecognitionModule,
  useSpeechRecognitionEvent,
} from "expo-speech-recognition";
import { useRef, useState } from "react";
import { Pressable, StyleSheet, Text } from "react-native";

import { fonts, radius, useStyles, useTheme, type Palette } from "../theme";

export function VoiceTaskButton({
  disabled = false,
  onTranscript,
  onError,
}: {
  disabled?: boolean;
  onTranscript: (text: string) => void;
  onError: (message: string) => void;
}) {
  const { colors } = useTheme();
  const styles = useStyles(makeStyles);
  const [listening, setListening] = useState(false);
  const delivered = useRef("");

  useSpeechRecognitionEvent("start", () => setListening(true));
  useSpeechRecognitionEvent("end", () => setListening(false));
  useSpeechRecognitionEvent("result", (event) => {
    const transcript = event.results[0]?.transcript?.trim() ?? "";
    if (event.isFinal && transcript && transcript !== delivered.current) {
      delivered.current = transcript;
      onTranscript(transcript);
    }
  });
  useSpeechRecognitionEvent("error", (event) => {
    setListening(false);
    if (event.error === "aborted") return;
    onError(event.message || "Не удалось распознать речь");
  });

  const toggle = async () => {
    if (listening) {
      ExpoSpeechRecognitionModule.stop();
      return;
    }
    delivered.current = "";
    const permission = await ExpoSpeechRecognitionModule.requestPermissionsAsync();
    if (!permission.granted) {
      onError("Разрешите доступ к микрофону и распознаванию речи в настройках устройства");
      return;
    }
    if (!ExpoSpeechRecognitionModule.isRecognitionAvailable()) {
      onError("Распознавание речи недоступно на этом устройстве");
      return;
    }
    ExpoSpeechRecognitionModule.start({
      lang: "ru-RU",
      interimResults: true,
      continuous: false,
      maxAlternatives: 1,
      addsPunctuation: true,
    });
  };

  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={listening ? "Остановить запись" : "Создать задачу голосом"}
      disabled={disabled}
      onPress={() => void toggle()}
      style={({ pressed }) => [
        styles.button,
        listening && styles.listening,
        disabled && styles.disabled,
        pressed && styles.pressed,
      ]}
    >
      <Feather name={listening ? "square" : "mic"} size={17} color={listening ? colors.onStrong : colors.primaryText} />
      <Text style={[styles.text, listening && styles.listeningText]}>
        {listening ? "Слушаю… Нажмите, чтобы завершить" : "Заполнить задачу голосом"}
      </Text>
    </Pressable>
  );
}

const makeStyles = (colors: Palette) =>
  StyleSheet.create({
    button: {
      minHeight: 46,
      borderRadius: radius.md,
      borderWidth: 1,
      borderColor: colors.primary,
      backgroundColor: colors.primarySoft,
      flexDirection: "row",
      alignItems: "center",
      justifyContent: "center",
      gap: 8,
      paddingHorizontal: 14,
    },
    listening: { backgroundColor: colors.strong, borderColor: colors.strong },
    text: { color: colors.primaryText, fontSize: 13, fontFamily: fonts.bold },
    listeningText: { color: colors.onStrong },
    disabled: { opacity: 0.45 },
    pressed: { opacity: 0.78 },
  });
