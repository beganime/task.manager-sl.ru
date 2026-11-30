import { useEffect, useMemo, useRef, useState } from "react";
import { Animated, Easing, Image, Pressable, StyleSheet, Text, View } from "react-native";

import { fonts, radius, spacing, useStyles, type Palette } from "../theme";

/** Варианты настроения кота-маскота под разные состояния интерфейса. */
export type CatVariant = "building" | "moving" | "ready" | "error" | "empty" | "busy" | "extra";

const CAT_SOURCES: Record<CatVariant, number> = {
  building: require("../../assets/cats/cat-building.gif"),
  moving: require("../../assets/cats/cat-moving.gif"),
  ready: require("../../assets/cats/cat-ready.gif"),
  error: require("../../assets/cats/cat-error.gif"),
  empty: require("../../assets/cats/cat-empty.gif"),
  busy: require("../../assets/cats/cat-busy.gif"),
  extra: require("../../assets/cats/cat-extra.gif"),
};

/** Фразы кота: при каждом показе выбирается случайная из подходящих. */
const CAT_PHRASES: Record<CatVariant, string[]> = {
  building: [
    "Строим страницу…",
    "Бежим строить страницу…",
    "Сейчас всё загрузим…",
    "Кот уже несёт данные…",
    "Подождите, кот замешивает раствор…",
    "Кирпичик к кирпичику — почти готово…",
    "Кот достаёт данные из кладовой…",
  ],
  moving: [
    "Открываем страницу…",
    "Переходим, переходим…",
    "Складываем задачи по полочкам…",
    "Кот уже бежит впереди…",
    "Шаг влево, шаг вправо — и мы на месте…",
    "Дорогу коту — несём страницу!",
  ],
  ready: [
    "Готово, страница собрана!",
    "Всё на месте.",
    "Собрано и проверено котом.",
    "Можно работать — кот дежурит рядом.",
    "Порядок! Кот всё расставил.",
  ],
  error: [
    "Не загрузилось… кот уже чинит",
    "Что-то пошло не так — попробуем ещё раз?",
    "Кот уронил данные, сейчас поднимет",
    "Ой. Кот споткнулся о сервер",
    "Не беда — у кота девять жизней и столько же попыток",
    "Кот уже зовёт подмогу, ещё разок?",
  ],
  empty: [
    "Задач пока нет — кот доволен",
    "Пусто. Можно выдохнуть.",
    "Ничего нет — и это прекрасно",
    "Кот проверил дважды: действительно пусто",
    "Тишина и порядок. Кот мурлычет",
    "Свободное место для новых свершений",
  ],
  busy: [
    "Задач много — кот напрягся",
    "Работы невпроворот, держимся!",
    "Больше пяти задач — кот вызывает подмогу",
    "Кот подсчитал: горячо! Но справимся",
    "Столько дел… кот уже закатал лапы",
  ],
  extra: [
    "Кот просто заглянул поздороваться",
    "Мяу! Всё под контролем",
    "Кот дежурит на этой странице",
  ],
};

/** Случайная фраза выбирается один раз на монтирование, без мигания. */
function pickPhrase(variant: CatVariant): string {
  const phrases = CAT_PHRASES[variant];
  return phrases[Math.floor(Math.random() * phrases.length)] ?? phrases[0] ?? "";
}

/** Шуточные мотивашки: кот говорит их по нажатию на странице «Мой день». */
export const MOTIVATION_PHRASES = [
  "Давай работай!",
  "Удачного дня!",
  "Ты справишься — кот верит",
  "Задачи сами себя не сделают",
  "Работаем, котик с тобой",
  "Ещё одна задача — и на молочко",
  "Погнали, дедлайны не ждут!",
  "Сделал задачу — погладь кота",
  "Фокус, фокус и ещё раз фокус",
  "Мяу! Это значит «вперёд»",
  "Кто рано встаёт, тот задачи закрывает",
  "Сегодня ты машина продуктивности",
  "Кот гордится каждой галочкой",
  "Не откладывай — кот всё видит",
  "Маленький шаг — тоже шаг",
  "Кофе, кот и чёткий план — рецепт дня",
  "Сначала дела, потом мурчание",
  "Ты уже ближе к цели, чем вчера",
  "Кот уверен: сегодня всё получится",
  "Разбей слона на котиков — и вперёд",
  "Отличный день, чтобы всё успеть!",
  "Кот разминался — теперь твоя очередь",
];

/** Фразы для кота на странице задач. */
export const TASK_CAT_PHRASES = [
  "Закрывай задачи — кот следит",
  "Одна галочка — один довольный кот",
  "Кот уже выбрал, с чего начать: с верхней!",
  "По задаче в час — и список растает",
  "Кот верит: этот список тебе по лапам",
  "Галочки греют коту душу",
  "Сделал задачу — погладь кота",
  "Кот мурлычет за каждый выполненный пункт",
  "Не бойся списка — кот рядом",
  "Сложную задачу кот разрешает разбить на части",
  "Список длинный? У кота и хвост длинный",
  "Кот подсчитал: ты справляешься!",
  "Дедлайн — это просто дата, ты сильнее",
  "Кот советует: начни с самой маленькой",
  "Каждая закрытая задача — лишняя минута на мурчание",
];

/** Фразы для кота на странице календаря. */
export const CALENDAR_CAT_PHRASES = [
  "Планируй — кот запомнит",
  "Хороший план — половина мурчания",
  "Кот уже отметил важные дни коготком",
  "Загляни вперёд — там всё под контролем",
  "Кот любит, когда дедлайны видны заранее",
  "Неделя выглядит вполне проходимой!",
  "Кот советует: оставь себе вечер на отдых",
  "Дата выбрана — кот одобряет",
  "Календарь полный? Значит, жизнь кипит!",
  "Кот держит расписание в голове. Ну почти",
  "Не забудь про встречу — кот напомнит",
  "Свободный день в календаре — подарок судьбы",
  "Кот проверил: время ещё есть",
  "План на месяц? Кот впечатлён",
];

/**
 * Фразы кота для «Входящих»: зависят от того, сколько уведомлений
 * и есть ли непрочитанные. Смешиваем с общими мотивашками.
 */
export function inboxCatPhrases(unread: number, total: number): string[] {
  if (total === 0) {
    return [
      "У вас пока нет уведомлений — тишина и порядок",
      "Входящие пусты — кот спокоен",
      "Ни одного письма — кот даже проверил дважды",
      "Пусто! Значит, всё под контролем",
      "Кот дежурит: как только что-то придёт — скажет",
      ...MOTIVATION_PHRASES.slice(0, 6),
    ];
  }
  if (unread === 0) {
    return [
      "Вы уже прочитали все уведомления — кот гордится",
      "Всё прочитано! Кот снимает шляпу",
      "Ноль непрочитанных — образцовый порядок",
      "Входящие разобраны — можно и отдохнуть",
      "Кот проверил: вы ничего не пропустили",
      ...MOTIVATION_PHRASES.slice(0, 6),
    ];
  }
  return [
    `У вас ${unread} непрочитанных — кот уже несёт`,
    `Кот насчитал ${unread} новых уведомлений`,
    `${unread} ждут вашего внимания — кот подскажет, где важное`,
    "Свежие новости! Кот рекомендует заглянуть",
    "Кот разложил уведомления по полочкам — читайте",
    "Непрочитанное — это не страшно, кот рядом",
    ...MOTIVATION_PHRASES.slice(0, 6),
  ];
}

function pickFrom(pool: string[], except?: string): string {
  const options = pool.filter((phrase) => phrase !== except);
  return options[Math.floor(Math.random() * options.length)] ?? pool[0] ?? "Мяу!";
}

/**
 * Кот-мотиватор: тап по коту — новая шуточная фраза.
 * Фразы и облик кота можно настроить под конкретную страницу.
 * Немного подпрыгивает при нажатии, чтобы было приятно тыкать.
 */
export function MotivatorCat({ phrases, variant = "ready", size = 56 }: { phrases?: string[]; variant?: CatVariant; size?: number }) {
  const styles = useStyles(makeStyles);
  const pool = phrases && phrases.length > 0 ? phrases : MOTIVATION_PHRASES;
  const poolKey = pool.join("");
  const [phrase, setPhrase] = useState(() => pickFrom(pool));
  const bounce = useRef(new Animated.Value(0)).current;

  // Состав фраз поменялся (например, пришло новое число уведомлений) — кот говорит новое.
  useEffect(() => {
    setPhrase((current) => (pool.includes(current) ? current : pickFrom(pool)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [poolKey]);

  const onPress = () => {
    setPhrase((current) => pickFrom(pool, current));
    Animated.sequence([
      Animated.timing(bounce, { toValue: -8, duration: 120, easing: Easing.out(Easing.ease), useNativeDriver: true }),
      Animated.spring(bounce, { toValue: 0, friction: 4, tension: 120, useNativeDriver: true }),
    ]).start();
  };

  return (
    <View style={styles.motivator}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Кот-мотиватор"
        accessibilityHint="Нажмите, и кот скажет что-нибудь ободряющее"
        onPress={onPress}
        style={({ pressed }) => [pressed && styles.pressed]}
      >
        <Animated.View style={{ transform: [{ translateY: bounce }] }}>
          <Image source={CAT_SOURCES[variant]} style={{ width: size, height: size, borderRadius: size / 4 }} />
        </Animated.View>
      </Pressable>
      <View style={styles.motivatorBubble}>
        <Text style={styles.motivatorPhrase}>{phrase}</Text>
      </View>
    </View>
  );
}

/**
 * Кот-маскот: анимированный GIF + реплика. Используется в состояниях
 * загрузки, пустых списках, ошибках и перегруженных списках задач.
 */
export function CatMascot({ variant, phrase, size = 96 }: { variant: CatVariant; phrase?: string; size?: number }) {
  const styles = useStyles(makeStyles);
  const text = useMemo(() => phrase ?? pickPhrase(variant), [variant, phrase]);
  // Лёгкое «дыхание»: кот чуть покачивается, чтобы экран не выглядел зависшим.
  const bob = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(bob, { toValue: 1, duration: 900, easing: Easing.inOut(Easing.ease), useNativeDriver: true }),
        Animated.timing(bob, { toValue: 0, duration: 900, easing: Easing.inOut(Easing.ease), useNativeDriver: true }),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [bob]);

  return (
    <View style={styles.wrap}>
      <Animated.View
        style={{
          transform: [
            {
              translateY: bob.interpolate({ inputRange: [0, 1], outputRange: [0, -5] }),
            },
          ],
        }}
      >
        <Image source={CAT_SOURCES[variant]} style={{ width: size, height: size, borderRadius: size / 4 }} />
      </Animated.View>
      <View style={styles.bubble}>
        <Text style={styles.phrase}>{text}</Text>
      </View>
    </View>
  );
}

/** Скелетон-строки под котом: видно, что список вот-вот появится. */
export function SkeletonRows({ count = 3 }: { count?: number }) {
  const styles = useStyles(makeStyles);
  const pulse = useRef(new Animated.Value(0.45)).current;

  useEffect(() => {
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(pulse, { toValue: 1, duration: 700, useNativeDriver: true }),
        Animated.timing(pulse, { toValue: 0.45, duration: 700, useNativeDriver: true }),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [pulse]);

  return (
    <View style={styles.skeletons}>
      {Array.from({ length: count }).map((_, index) => (
        <Animated.View key={index} style={[styles.skeletonRow, { opacity: pulse, width: `${88 - index * 9}%` }]} />
      ))}
    </View>
  );
}

const makeStyles = (colors: Palette) =>
  StyleSheet.create({
    wrap: { alignItems: "center", gap: spacing.sm + 2, paddingVertical: spacing.md },
    bubble: {
      backgroundColor: colors.surface,
      borderWidth: 1,
      borderColor: colors.border,
      borderRadius: radius.pill,
      paddingHorizontal: 14,
      paddingVertical: 7,
      maxWidth: 300,
    },
    phrase: { color: colors.textMuted, fontSize: 13, fontFamily: fonts.bold, textAlign: "center" },
    motivator: { flexDirection: "row", alignItems: "center", gap: spacing.sm + 2 },
    motivatorBubble: {
      flexShrink: 1,
      backgroundColor: colors.surface,
      borderWidth: 1,
      borderColor: colors.border,
      borderRadius: radius.pill,
      paddingHorizontal: 14,
      paddingVertical: 7,
    },
    motivatorPhrase: { color: colors.textMuted, fontSize: 13, fontFamily: fonts.bold },
    pressed: { opacity: 0.85 },
    skeletons: { gap: 10, alignItems: "center", marginTop: spacing.sm },
    skeletonRow: {
      height: 46,
      borderRadius: radius.md,
      backgroundColor: colors.surfaceSolid,
      borderWidth: 1,
      borderColor: colors.border,
    },
  });
