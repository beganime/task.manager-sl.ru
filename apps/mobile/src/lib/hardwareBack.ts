import { useEffect } from "react";
import { BackHandler } from "react-native";

/**
 * Цепочка обработчиков аппаратной кнопки «назад» (Android).
 * Экраны регистрируют свои обработчики; срабатывает самый свежий,
 * вернувший true («нажатие обработано»). Если никто не обработал —
 * система завершает приложение, как обычно.
 */
type BackPressHandler = () => boolean;

const handlers: BackPressHandler[] = [];
let listenerAttached = false;

function ensureListener() {
  if (listenerAttached) return;
  listenerAttached = true;
  BackHandler.addEventListener("hardwareBackPress", () => {
    for (let index = handlers.length - 1; index >= 0; index -= 1) {
      if (handlers[index]?.()) return true;
    }
    return false;
  });
}

/**
 * Регистрирует обработчик «назад», пока компонент смонтирован.
 * Обработчик должен вернуть true, если он выполнил навигацию назад,
 * и false — чтобы передать нажатие уровню ниже.
 */
export function useBackHandler(handler: BackPressHandler) {
  useEffect(() => {
    ensureListener();
    handlers.push(handler);
    return () => {
      const index = handlers.indexOf(handler);
      if (index >= 0) handlers.splice(index, 1);
    };
  }, [handler]);
}
