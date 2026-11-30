import { useState } from "react";
import { ScrollView, Text, View } from "react-native";
import { api } from "../api/client";
import { useLayout } from "../lib/layout";
import { useTheme } from "../theme";
import type { TaskFolder, TaskListItem } from "../types";
import { Chip, ErrorText, Field, ModalScreen, PrimaryButton, SecondaryButton } from "./ui";

export function TaskFolders({ token, folders, selected, onSelect, onChanged, movingTask, onMoveClose }: {
  token: string; folders: TaskFolder[]; selected: string; onSelect: (id: string) => void;
  onChanged: () => void; movingTask: TaskListItem | null; onMoveClose: () => void;
}) {
  const { gutter } = useLayout();
  const { colors } = useTheme();
  const [editing, setEditing] = useState<TaskFolder | "new" | null>(null);
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const current = folders.find(f => String(f.id) === selected);
  function openEditor(folder: TaskFolder | "new") {
    setEditing(folder); setName(folder === "new" ? "" : folder.name); setError(""); setConfirmDelete(false);
  }
  async function act(operation: () => Promise<void>, refresh = true) {
    setBusy(true); setError("");
    try { await operation(); if (refresh) onChanged(); }
    catch (e) { setError(e instanceof Error ? e.message : "Не удалось сохранить папку"); }
    finally { setBusy(false); }
  }
  return <View style={{ marginBottom: 12 }}>
    <View style={{ paddingHorizontal: gutter, flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginBottom: 8 }}>
      <Text style={{ color: colors.textMuted }}>Папки</Text>
      <Chip icon="plus" label="Новая папка" active={false} onPress={() => openEditor("new")} />
    </View>
    <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ paddingHorizontal: gutter, gap: 8, paddingBottom: 8 }}>
      {[["all", "Все папки"], ["telegram", "Из Telegram"], ["projects", "Из проектов"], ["unfiled", "Без папки"]].map(([id, label]) =>
        <Chip key={id} icon="folder" label={label!} active={selected === id} onPress={() => onSelect(id!)} />)}
      {folders.map(f => <Chip key={f.id} icon="folder" label={f.name} active={selected === String(f.id)} onPress={() => onSelect(String(f.id))} />)}
    </ScrollView>
    {current ? <View style={{ paddingHorizontal: gutter, alignItems: "flex-start" }}><Chip icon="edit-2" label="Настроить папку" active={false} onPress={() => openEditor(current)} /></View> : null}
    <ModalScreen visible={editing !== null} title={editing === "new" ? "Новая папка" : "Настройки папки"} onClose={() => { if (!busy) setEditing(null); }}>
      <View style={{ gap: 14 }}>
        <Field label="Название папки" value={name} onChangeText={setName} maxLength={80} placeholder="Например, важное на неделю" />
        <Text style={{ color: colors.textMuted }}>Папка видна только вам. Проекты и доступ коллег не меняются.</Text>
        {error ? <ErrorText>{error}</ErrorText> : null}
        <PrimaryButton title="Сохранить папку" disabled={!name.trim()} loading={busy} onPress={() => void act(async () => {
          if (!editing) return;
          const saved = editing === "new" ? await api.createFolder(token, name.trim()) : await api.renameFolder(token, editing.id, name.trim());
          setEditing(null); onSelect(String(saved.id));
        }, editing !== "new")} />
        {editing && editing !== "new" ? <>
          {confirmDelete ? <Text style={{ color: colors.textMuted }}>Удалить папку? Задачи сохранятся и останутся доступны в списке «Без папки».</Text> : null}
          <SecondaryButton danger disabled={busy} title={confirmDelete ? "Да, удалить папку" : "Удалить папку"} onPress={() => {
            if (!confirmDelete) { setConfirmDelete(true); return; }
            void act(async () => { await api.deleteFolder(token, editing.id); setEditing(null); onSelect("all"); }, false);
          }} />
        </> : null}
      </View>
    </ModalScreen>
    <ModalScreen visible={movingTask !== null} title="Переместить в папку" onClose={() => { if (!busy) { onMoveClose(); setError(""); } }}>
      <View style={{ gap: 12 }}>
        <Text style={{ color: colors.text }}>{movingTask?.title}</Text>
        {error ? <ErrorText>{error}</ErrorText> : null}
        {[{ id: null, name: "Без папки" }, ...folders].map(f => <SecondaryButton key={f.id ?? "none"} icon="folder" title={f.name} disabled={busy} onPress={() => void act(async () => {
          if (movingTask) await api.moveTask(token, movingTask.id, f.id);
          onMoveClose();
        })} />)}
        {!folders.length ? <Text style={{ color: colors.textMuted }}>Сначала создайте папку кнопкой «Новая папка» над списком задач.</Text> : null}
      </View>
    </ModalScreen>
  </View>;
}
