import { useSyncExternalStore } from "react";
import { parsePreference, resolveScheme, type Preference } from "./appearance";

// 首屏脚本在样式加载前读一次存储。复用它的选择和键，避免 React 挂载时短暂切回白天。
const root = document.documentElement;
const key = root.dataset.appearanceKey!;
const media = window.matchMedia("(prefers-color-scheme: dark)");
const listeners = new Set<() => void>();
let preference = parsePreference(root.dataset.preference);

/** 普通页面、挂到 body 的弹层、独立创建的提示消息共享同一个快照。 */
function snapshot() {
  return { preference, scheme: resolveScheme(preference, media.matches) };
}
let current = snapshot();

function update(next: Preference) {
  preference = next;
  const value = snapshot();
  // 模块下载期间系统可能刚好换色，即使快照没变也要校准启动脚本留下的底色。
  if (value.preference === current.preference && value.scheme === current.scheme && root.dataset.theme === value.scheme) return;
  current = value;
  root.dataset.preference = preference;
  root.dataset.theme = current.scheme;
  listeners.forEach(notify => notify());
}

function syncSystem() {
  update(preference);
}

function syncStorage(event: StorageEvent) {
  // 另一个标签页清空本地偏好时恢复跟随系统。这里不回写，避免标签页之间反复触发。
  if (event.key === key || event.key === null) update(parsePreference(event.newValue));
}

function subscribe(notify: () => void) {
  listeners.add(notify);
  if (listeners.size === 1) {
    media.addEventListener("change", syncSystem);
    window.addEventListener("storage", syncStorage);
    syncSystem();
  }
  return () => {
    listeners.delete(notify);
    if (!listeners.size) {
      media.removeEventListener("change", syncSystem);
      window.removeEventListener("storage", syncStorage);
    }
  };
}

export function chooseAppearance(value: Preference) {
  update(value);
  try {
    localStorage.setItem(key, value);
  } catch {
    // 存储被禁用或已满时仍可在当前页面切换，不阻塞行程操作。
  }
}

export function useAppearance() {
  return useSyncExternalStore(subscribe, () => current);
}
