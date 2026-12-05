import { useEffect, useRef, useState } from "react";
import { Text, View } from "react-native";
import { api } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { getPreference, setPreference, removePreference } from "../lib/storage";
import { todayKey } from "../lib/dates";
import { fonts, useTheme } from "../theme";
import type {
  PayAction,
  PayInput,
  PayKind,
  PayMember,
  PayMethod,
  PayPage,
  StaffPayment,
  WalletSummary,
} from "../types";
import { formatAmount } from "./CompanyFinance";
import { Chip, ErrorText, Field, GlassCard, ModalScreen, PrimaryButton, SecondaryButton } from "./ui";

const kinds = {
  salary: "Зарплата",
  advance: "Аванс",
  bonus: "Премия",
  overtime: "Сверхурочные",
  transfer: "Перевод сотруднику",
};
const statuses = {
  scheduled: "Запланировано",
  pending: "Ожидает ответа получателя",
  disputed: "Не получено · на сверке",
  received: "Получено",
  returned: "Возврат подтверждён",
  cancelled: "План отменён",
};
const buttons: Record<PayAction, string> = {
  issue: "Отметить выдачу",
  receive: "Получил",
  dispute: "Не получил",
  confirm_late: "Получил после сверки",
  return: "Деньги возвращены",
  cancel: "Отменить план",
};
const prompts: Record<PayAction, string> = {
  issue: "Деньги уже переданы сотруднику указанным способом?",
  receive: "Вы проверили сумму и получили деньги?",
  dispute: "Сообщить отправителю, что деньги не поступили?",
  confirm_late: "После сверки деньги получены в полном объёме?",
  return: "Сверка завершена и вся сумма находится у отправителя?",
  cancel: "Отменить запланированную выплату?",
};
const stack = { gap: 10 };
const wrap = { flexDirection: "row", flexWrap: "wrap", gap: 8 } as const;
type ViewMode = "history" | "pending" | "form";
const message = (e: unknown) => (e instanceof Error ? e.message : "Не удалось обновить счёт");

export function EmployeeWallet({
  day,
  count = 0,
  version,
  onChange,
}: {
  day?: string;
  count?: number;
  version: number;
  onChange?: () => void;
}) {
  const { token, user } = useAuth();
  const { colors } = useTheme();
  const [info, setInfo] = useState<WalletSummary | null>(null);
  const [mode, setMode] = useState<ViewMode | null>(null);
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState("");
  const company = user?.role !== "personal" && user?.organization?.id;
  useEffect(() => {
    setInfo(null);
    setMode(null);
    setError("");
  }, [token, company]);
  useEffect(() => {
    if (!token || !company) return;
    let active = true;
    api
      .wallet(token)
      .then((res) => {
        if (active) {
          setInfo(res);
          setError("");
        }
      })
      .catch((e) => {
        if (active) setError(message(e));
      });
    return () => {
      active = false;
    };
  }, [token, company, version, revision]);
  if (!company || !user || !token) return null;
  if (error)
    return (
      <View style={stack}>
        <ErrorText>{error}</ErrorText>
        <SecondaryButton title="Обновить личный счёт" onPress={() => setRevision((v) => v + 1)} />
      </View>
    );
  if (!info || (day && !count && !info.can_payroll)) return null;
  const changed = () => {
    setRevision((v) => v + 1);
    onChange?.();
  };
  return (
    <View style={stack}>
      {day ? (
        <View style={wrap}>
          {count > 0 ? (
            <SecondaryButton title={`Выплаты на дату · ${count}`} onPress={() => setMode("history")} />
          ) : null}
          {info.can_payroll ? (
            <SecondaryButton title="Назначить выплату" icon="calendar" onPress={() => setMode("form")} />
          ) : null}
        </View>
      ) : (
        <GlassCard>
          <View style={stack}>
            <Text style={{ color: colors.textSubtle }}>Мой счёт</Text>
            <Text style={{ color: colors.text, fontFamily: fonts.bold, fontSize: 26 }}>
              {formatAmount(info.balance)}
            </Text>
            {info.pending > 0 ? (
              <PrimaryButton
                title={`Подтвердить получение · ${info.pending}`}
                onPress={() => setMode("pending")}
              />
            ) : null}
            <View style={wrap}>
              <SecondaryButton title="История операций" onPress={() => setMode("history")} />
              <SecondaryButton title="Перевести сотруднику" onPress={() => setMode("form")} />
            </View>
          </View>
        </GlassCard>
      )}
      {mode ? (
        <ModalScreen
          visible
          eyebrow={day ? day.split("-").reverse().join(".") : "Мой счёт"}
          title={
            mode === "form"
              ? day
                ? "Назначить выплату"
                : "Перевод сотруднику"
              : day
                ? "Выплаты на дату"
                : mode === "pending"
                  ? "Подтвердите получение"
                  : "История операций"
          }
          onClose={() => setMode(null)}
        >
          {mode === "form" ? (
            <PaymentForm
              token={token}
              userId={user.id}
              orgId={company}
              day={day}
              onSaved={() => {
                setMode("history");
                changed();
              }}
            />
          ) : (
            <PaymentList
              key={mode + String(day)}
              token={token}
              userId={user.id}
              day={day}
              pending={mode === "pending"}
              canPay={info.can_payroll}
              version={version + revision}
              onChange={changed}
            />
          )}
        </ModalScreen>
      ) : null}
    </View>
  );
}

function PaymentForm({
  token,
  userId,
  orgId,
  day,
  onSaved,
}: {
  token: string;
  userId: number;
  orgId: number;
  day?: string;
  onSaved: () => void;
}) {
  const { colors } = useTheme();
  const [kind, setKind] = useState<PayKind>(day ? "salary" : "transfer");
  const [method, setMethod] = useState<PayMethod>("cash");
  const [amount, setAmount] = useState("");
  const [term, setTerm] = useState("");
  const [member, setMember] = useState<PayMember | null>(null);
  const [members, setMembers] = useState<PayMember[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  useEffect(() => {
    let active = true;
    const timer = setTimeout(() => {
      api
        .payMembers(token, term)
        .then((list) => {
          if (active) setMembers(list.filter((u) => day || u.id !== userId));
        })
        .catch((e) => {
          if (active) setError(message(e));
        });
    }, 150);
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [token, term, day, userId]);
  async function save() {
    if (lock.current || !member) return;
    const text = amount.trim().replace(",", ".");
    if (!/^\d{1,10}(\.\d{1,2})?$/.test(text) || Number(text) <= 0) {
      setError("Укажите положительную сумму с точностью до сотых.");
      return;
    }
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      const [whole = "", cents = ""] = text.split(".");
      const input: PayInput = {
        recipient_id: member.id,
        kind,
        method,
        amount: Number(whole) + "." + cents.padEnd(2, "0"),
        pay_day: day ?? null,
      };
      const storageKey = `wallet-retry:${orgId}:${userId}:${kind}:${member.id}:${method}:${input.amount}:${day ?? "now"}`;
      const key =
        (await getPreference(storageKey)) ||
        Date.now().toString(36) +
          "-" +
          Math.random().toString(36).slice(2) +
          "-" +
          Math.random().toString(36).slice(2);
      await setPreference(storageKey, key);
      if ((await getPreference(storageKey)) !== key)
        throw new Error("Для безопасного повтора операции разрешите локальное хранилище.");
      await api.createPayment(token, input, key);
      await removePreference(storageKey);
      onSaved();
    } catch (e) {
      setError(message(e));
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  return (
    <View style={stack}>
      {day ? (
        <View style={wrap}>
          {(["salary", "advance", "bonus", "overtime"] as const).map((k) => (
            <Chip key={k} label={kinds[k]} active={kind === k} onPress={() => setKind(k)} />
          ))}
        </View>
      ) : null}
      <Field
        label="Получатель"
        placeholder="Поиск по имени"
        value={term}
        onChangeText={(v) => {
          setTerm(v);
          setMember(null);
        }}
      />
      <View style={wrap}>
        {members.slice(0, 12).map((u) => (
          <Chip key={u.id} label={u.full_name} active={member?.id === u.id} onPress={() => setMember(u)} />
        ))}
      </View>
      <Field
        label="Сумма, TMT"
        placeholder="0,00"
        value={amount}
        onChangeText={setAmount}
        keyboardType="decimal-pad"
      />
      <View style={wrap}>
        <Chip label="На руки" active={method === "cash"} onPress={() => setMethod("cash")} />
        <Chip label="На карту" active={method === "card"} onPress={() => setMethod("card")} />
      </View>
      <Text style={{ color: colors.textSubtle }}>
        {day
          ? "В день выплаты отметьте выдачу после фактической передачи денег."
          : "Передайте деньги получателю, затем запишите перевод. Сумма спишется с вашего счёта и будет ждать подтверждения получателя."}
      </Text>
      {error ? <ErrorText>{error}</ErrorText> : null}
      <PrimaryButton
        title={day ? "Сохранить план" : "Деньги переданы · записать перевод"}
        disabled={!member || !amount || busy}
        loading={busy}
        onPress={() => void save()}
      />
    </View>
  );
}

function PaymentList({
  token,
  userId,
  day,
  pending,
  canPay,
  version,
  onChange,
}: {
  token: string;
  userId: number;
  day?: string;
  pending: boolean;
  canPay: boolean;
  version: number;
  onChange: () => void;
}) {
  const { colors } = useTheme();
  const [page, setPage] = useState<PayPage | null>(null);
  const [error, setError] = useState("");
  const [selection, setSelection] = useState<{ id: number; action: PayAction } | null>(null);
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  useEffect(() => {
    let active = true;
    api
      .payHistory(token, day, pending)
      .then((res) => {
        if (active) {
          setPage(res);
          setError("");
        }
      })
      .catch((e) => {
        if (active) setError(message(e));
      });
    return () => {
      active = false;
    };
  }, [token, day, pending, version]);
  async function apply() {
    if (!selection || lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      await api.payAction(token, selection.id, selection.action);
      setSelection(null);
      onChange();
    } catch (e) {
      setError(message(e));
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  async function more() {
    if (!page?.next_before || lock.current) return;
    lock.current = true;
    setBusy(true);
    try {
      const next = await api.payHistory(token, day, pending, page.next_before);
      setPage({ ...next, items: [...page.items, ...next.items] });
    } catch (e) {
      setError(message(e));
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  function actions(p: StaffPayment): PayAction[] {
    const me = p.recipient_id === userId;
    if (p.status === "scheduled" && canPay)
      return !me && p.pay_day <= todayKey() ? ["issue", "cancel"] : ["cancel"];
    if (p.status === "pending" && me) return ["receive", "dispute"];
    if (p.status === "disputed") {
      if (me) return ["confirm_late"];
      if (p.kind === "transfer" ? p.issuer_id === userId : canPay) return ["return"];
    }
    return [];
  }
  return (
    <View style={stack}>
      {error ? (
        <>
          <ErrorText>{error}</ErrorText>
          <SecondaryButton title="Обновить" onPress={onChange} />
        </>
      ) : null}
      {!page && !error ? <Text style={{ color: colors.textSubtle }}>Загружаем операции…</Text> : null}
      {page?.items.length === 0 ? (
        <Text style={{ color: colors.textSubtle }}>
          {pending ? "Все поступления обработаны." : "Операций пока нет."}
        </Text>
      ) : null}
      {page?.items.map((p) => (
        <GlassCard key={p.id}>
          <View style={stack}>
            <Text style={{ color: colors.text, fontFamily: fonts.bold, fontSize: 18 }}>
              {kinds[p.kind]} · {formatAmount(p.amount)}
            </Text>
            <Text style={{ color: colors.text }}>
              {p.issuer_name ? p.issuer_name + " → " : ""}
              {p.recipient_name}
            </Text>
            <Text style={{ color: colors.textSubtle }}>
              {p.pay_day.split("-").reverse().join(".")} · {p.method === "cash" ? "На руки" : "На карту"} ·{" "}
              {statuses[p.status]}
            </Text>
            {selection?.id === p.id && actions(p).includes(selection.action) ? (
              <>
                <Text style={{ color: colors.text }}>{prompts[selection.action]}</Text>
                <PrimaryButton title="Подтверждаю" loading={busy} onPress={() => void apply()} />
                <SecondaryButton title="Назад" disabled={busy} onPress={() => setSelection(null)} />
              </>
            ) : (
              <View style={wrap}>
                {actions(p).map((a) => (
                  <SecondaryButton
                    key={a}
                    title={buttons[a]}
                    disabled={busy}
                    onPress={() => setSelection({ id: p.id, action: a })}
                  />
                ))}
              </View>
            )}
          </View>
        </GlassCard>
      ))}
      {page?.next_before ? (
        <SecondaryButton title="Показать ещё" disabled={busy} onPress={() => void more()} />
      ) : null}
    </View>
  );
}
