import { useEffect, useState } from "react";
import { Keyboard, View } from "react-native";

import { useAuth } from "../auth/AuthContext";
import { dayToDueIso, isValidDayKey } from "../lib/dates";
import { deleteLocalTask, saveLocalTask, type LocalTask } from "../lib/localTasks";
import { spacing } from "../theme";
import type { TaskPriority, TaskStatus } from "../types";
import { DayPicker, EstimatePicker, PriorityPicker } from "./formParts";
import { Chip, ErrorText, Field, ModalScreen, PrimaryButton, SecondaryButton } from "./ui";

export function LocalTaskModal({ visible, task, initialDay, onClose, onSaved }: {
  visible: boolean;
  task?: LocalTask | null;
  initialDay?: string;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { user } = useAuth();
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [day, setDay] = useState("");
  const [priority, setPriority] = useState<TaskPriority>("medium");
  const [estimate, setEstimate] = useState<number | null>(null);
  const [status, setStatus] = useState<Extract<TaskStatus, "new" | "in_progress" | "done">>("new");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!visible) {
      Keyboard.dismiss();
      return;
    }
    setTitle(task?.title ?? "");
    setDescription(task?.description ?? "");
    setDay(task?.dueAt?.slice(0, 10) ?? initialDay ?? "");
    setPriority(task?.priority ?? "medium");
    setEstimate(task?.estimateMinutes ?? null);
    setStatus(task?.status ?? "new");
    setError("");
  }, [initialDay, task, visible]);

  const submit = async () => {
    if (!user || title.trim().length < 2) return;
    if (day && !isValidDayKey(day)) { setError("Укажите дату в формате ГГГГ-ММ-ДД"); return; }
    setSaving(true);
    try {
      await saveLocalTask(user.id, {
        title: title.trim(), description: description.trim(), dueAt: day ? dayToDueIso(day) : null,
        priority, estimateMinutes: estimate, status,
      }, task?.id);
      onSaved();
    } catch { setError("Не удалось сохранить локальную задачу"); }
    finally { setSaving(false); }
  };

  const remove = async () => {
    if (!user || !task) return;
    await deleteLocalTask(user.id, task.id);
    onSaved();
  };

  return <ModalScreen visible={visible} onClose={onClose} eyebrow="Только на этом устройстве" title={task ? "Личная задача" : "Новая личная задача"}>
    <Field label="Название" value={title} onChangeText={setTitle} placeholder="Что нужно сделать" autoFocus />
    <Field label="Описание" value={description} onChangeText={setDescription} multiline placeholder="Необязательно" />
    <DayPicker value={day} onChange={setDay} />
    <EstimatePicker value={estimate} onChange={setEstimate} />
    <PriorityPicker value={priority} onChange={setPriority} />
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: spacing.sm }}>
      <Chip label="Новая" active={status === "new"} onPress={() => setStatus("new")} />
      <Chip label="В работе" active={status === "in_progress"} onPress={() => setStatus("in_progress")} />
      <Chip label="Выполнена" active={status === "done"} onPress={() => setStatus("done")} />
    </View>
    {error ? <ErrorText>{error}</ErrorText> : null}
    <View style={{ gap: spacing.sm }}><PrimaryButton title="Сохранить локально" icon="check" onPress={() => void submit()} loading={saving} disabled={title.trim().length < 2} />
      {task ? <SecondaryButton title="Удалить" icon="trash-2" danger onPress={() => void remove()} /> : null}
    </View>
  </ModalScreen>;
}
