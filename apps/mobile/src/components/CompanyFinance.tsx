import { useEffect, useRef, useState } from "react";
import { StyleSheet, Text, View } from "react-native";
import { api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { isValidDayKey, todayKey } from "../lib/dates";
import { fonts, useTheme } from "../theme";
import type { CompanyLedger, EntryKind, FinanceAccess } from "../types";
import { ErrorText, Field, GlassCard, ModalScreen, PrimaryButton, SecondaryButton } from "./ui";

type FinanceView = EntryKind | "journal";
const denied: FinanceAccess = {view_ledger: false, post_income: false, post_expense: false};

export function useCompanyFinance(refresh: number | boolean) {
  const {token, user} = useAuth();
  const [access, setAccess] = useState<{token: string; rights: FinanceAccess} | null>(null);
  const [view, setView] = useState<FinanceView | null>(null);
  const companyId = user?.role !== "personal" ? user?.organization?.id : null;
  useEffect(() => {
    setView(null);
    setAccess(null);
  }, [token, companyId]);
  useEffect(() => {
    if (!token || !companyId) return;
    let active = true;
    api.financeAccess(token).then(rights => {
      if (active) setAccess({token, rights});
    }).catch(() => { if (active) setAccess(null); });
    return () => { active = false; };
  }, [token, companyId, refresh]);
  const rights = access && access.token === token && companyId ? access.rights : denied;
  const available = rights.view_ledger || rights.post_income || rights.post_expense;
  const allowed = view === "journal" ? available : view === "income" ? rights.post_income : rights.post_expense;
  const modal = view && token && allowed ? (
    <ModalScreen visible onClose={() => setView(null)} eyebrow="Финансы компании"
      title={view === "journal" ? (rights.view_ledger ? "Общий счёт" : "Мои операции") : view === "income" ? "Добавить доход" : "Добавить расход"}>
      {view === "journal" ? <Journal key={rights.view_ledger ? "company" : "mine"} token={token} /> :
        <EntryForm key={view} token={token} kind={view} onSaved={() => setView("journal")} />}
    </ModalScreen>
  ) : null;
  return {rights, available, open: setView, modal};
}

export function formatAmount(value: string) {
  const [integer = "0", fraction = "00"] = value.split(".");
  return integer.replace(/\B(?=(\d{3})+(?!\d))/g, " ") + "," + fraction + " TMT";
}

function shownDate(day: string) {
  return day.split("-").reverse().join(".");
}

function Journal({token}: {token: string}) {
  const {colors} = useTheme();
  const {user} = useAuth();
  const canVoid = user?.is_superadmin || user?.role === "admin" || user?.role === "leader" || user?.role === "superadmin";
  const [voidId, setVoidId] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const [ledger, setLedger] = useState<CompanyLedger | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let active = true;
    setError("");
    setBusy(true);
    api.companyLedger(token).then(result => { if (active) setLedger(result); })
      .catch((e: Error) => { if (active) { setLedger(null); setError(e.message); } })
      .finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [token, refresh]);

  async function voidSelected() {
    if (voidId === null || busy) return;
    setBusy(true); setError("");
    try {
      await api.voidFinanceEntry(token, voidId, reason.trim());
      setVoidId(null); setReason(""); setRefresh(v => v + 1);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось отменить запись");
      setBusy(false);
    }
  }

  async function more() {
    if (!ledger?.next_before || busy) return;
    setBusy(true); setError("");
    try {
      const next = await api.companyLedger(token, ledger.next_before);
      if ((next.balance === null) !== (ledger.balance === null)) {
        setLedger(null); setRefresh(value => value + 1);
      } else {
        setLedger({...next, entries: [...ledger.entries, ...next.entries]});
      }
    } catch (e) {
      setLedger(null); setError(e instanceof Error ? e.message : "Ошибка загрузки");
    } finally { setBusy(false); }
  }

  return <View style={styles.stack}>
    {error ? <><ErrorText>{error}</ErrorText><SecondaryButton title="Повторить" onPress={() => setRefresh(v => v + 1)} /></> : null}
    {busy && !ledger ? <Text style={{color:colors.textSubtle}}>Загружаем операции…</Text> : null}
    {ledger?.balance != null && ledger.income != null && ledger.expense != null ? <GlassCard>
      <Text style={{color:colors.textSubtle}}>Остаток компании</Text>
      <Text style={[styles.balance,{color:colors.text}]}>{formatAmount(ledger.balance)}</Text>
      <Text style={{color:colors.text}}>Доходы за всё время · {formatAmount(ledger.income)}</Text>
      <Text style={{color:colors.text}}>Расходы за всё время · {formatAmount(ledger.expense)}</Text>
    </GlassCard> : null}
    {ledger?.entries.map(item => <GlassCard key={item.id}>
      <Text style={[styles.value,{color:item.kind === "income" ? colors.success : colors.danger}]}>
        {item.kind === "income" ? "+ " : "− "}{formatAmount(item.amount)}
      </Text>
      <Text style={{color:colors.text}}>{item.category}</Text>
      <Text style={{color:colors.textSubtle}}>{shownDate(item.business_date)} · {item.author_name}</Text>
      {item.note ? <Text style={{color:colors.text}}>{item.note}</Text> : null}
      {item.voided_at ? <Text style={{color:colors.textSubtle}}>Отменена · {item.voided_by_name} · {item.void_reason}</Text> :
        !item.payroll_id && canVoid && (voidId === item.id ? <View style={styles.stack}>
          <Field label="Причина отмены" value={reason} onChangeText={setReason} maxLength={500} />
          <PrimaryButton title="Подтвердить отмену" disabled={reason.trim().length < 2 || busy} onPress={() => void voidSelected()} />
          <SecondaryButton title="Оставить запись" disabled={busy} onPress={() => setVoidId(null)} />
        </View> : <SecondaryButton title="Отменить запись" disabled={busy} onPress={() => { setVoidId(item.id); setReason(""); }} />)}
    </GlassCard>)}
    {ledger && !ledger.entries.length ? <Text style={{color:colors.textSubtle}}>Операций пока нет.</Text> : null}
    {ledger?.next_before ? <SecondaryButton title="Показать ещё" onPress={() => void more()} disabled={busy} /> : null}
  </View>;
}

function EntryForm({token, kind, onSaved}: {token: string; kind: EntryKind; onSaved: () => void}) {
  const [amount, setAmount] = useState("");
  const [day, setDay] = useState(todayKey);
  const [category, setCategory] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const sending = useRef(false);
  // Scoped to this author and draft. Network retries reuse the same key.
  const [requestKey] = useState(() => Date.now().toString(36) + "-" + Math.random().toString(36).slice(2) + "-" + Math.random().toString(36).slice(2));
  async function save() {
    if (sending.current) return;
    const normalized = amount.trim().replace(",", ".");
    if (!/^\d{1,10}(\.\d{1,2})?$/.test(normalized) || Number(normalized) <= 0) {
      setError("Введите положительную сумму с точностью до двух знаков."); return;
    }
    if (!isValidDayKey(day) || !category.trim()) {
      setError("Укажите дату операции и категорию."); return;
    }
    sending.current = true; setBusy(true); setError("");
    try {
      await api.postFinanceEntry(token, {request_key:requestKey, kind, amount:normalized, business_date:day, category:category.trim(), note:note.trim()});
      onSaved();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Не удалось сохранить операцию");
    } finally { sending.current = false; setBusy(false); }
  }
  return <View style={styles.stack}>
    <Field label="Сумма, TMT" value={amount} onChangeText={setAmount} keyboardType="decimal-pad" placeholder="0,00" editable={!busy} />
    <Field label="Категория" value={category} onChangeText={setCategory} maxLength={80}
      placeholder={kind === "income" ? "Например, оплата клиента" : "Например, доставка"} editable={!busy} />
    <Field label="Дата операции" value={day} onChangeText={setDay} placeholder="ГГГГ-ММ-ДД" hint="Год-месяц-день" editable={!busy} />
    <Field label="Комментарий" value={note} onChangeText={setNote} maxLength={500} multiline editable={!busy} placeholder="За что получены или потрачены деньги" />
    {error ? <ErrorText>{error}</ErrorText> : null}
    <PrimaryButton title={kind === "income" ? "Записать доход" : "Записать расход"} loading={busy} onPress={() => void save()} />
  </View>;
}

const styles = StyleSheet.create({
  stack: {gap:14},
  balance: {fontFamily:fonts.bold, fontSize:28, marginVertical:8},
  value: {fontFamily:fonts.bold, fontSize:18, marginBottom:5},
});
