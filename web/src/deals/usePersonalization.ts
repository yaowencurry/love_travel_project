import { useEffect, useState } from "react";
import type { Results } from "./types";
import { matchProfile, type Match } from "./preferences";
import { changed as profileChanged, readShelf } from "../coach/store";

/** 档案只在主动启用时读取。跨标签页仅响应档案本身变化，不因另一个行程保存草稿而重置。 */
export function usePersonalization(
  source: Results,
  sessionId: string,
  reset: () => void,
  fail: (msg: string) => void,
) {
  const [match, setMatch] = useState<Match>();
  function update(value?: Match) {
    setMatch(value);
    reset();
  }
  useEffect(() => {
    const clear = (event: Event) => {
      if (
        event instanceof StorageEvent &&
        event.key &&
        event.key !== "travel:coach:v1"
      )
        return;
      update();
    };
    window.addEventListener(profileChanged, clear);
    window.addEventListener("storage", clear);
    return () => {
      window.removeEventListener(profileChanged, clear);
      window.removeEventListener("storage", clear);
    };
  }, [sessionId]);
  function activate() {
    if (match) {
      update();
      return;
    }
    try {
      const row = readShelf().current;
      const v = matchProfile(
        source,
        row?.profile,
        row?.trips[sessionId],
        new Date().toLocaleDateString("sv-SE"),
      );
      if (!v.preferences.length && !v.rejected.length) {
        fail("暂无适用的偏好或拒绝记录，请检查旅行记忆。");
        return;
      }
      update(v);
    } catch {
      fail("无法读取本机偏好，仍可手动比价。");
    }
  }

  return { match, activate };
}
