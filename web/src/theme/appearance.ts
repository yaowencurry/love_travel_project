/** 偏好决定是否跟随系统。保存原始选择，不能把“跟随系统”固化为当时的颜色。 */
export type Preference = "light" | "dark" | "system";
export type Scheme = Exclude<Preference, "system">;

export function parsePreference(value: string | null | undefined): Preference {
  return value === "light" || value === "dark" ? value : "system";
}

export function resolveScheme(preference: Preference, systemDark: boolean): Scheme {
  return preference === "system" ? (systemDark ? "dark" : "light") : preference;
}

/** 下载的礼物卡和明信片在独立文档打开。只带走配色，系统模式在阅读端解析，打印沿用纸色。 */
export function offlineCardStyle(preference: Preference): string {
  if (preference === "light") return "";
  const media = preference === "dark" ? "screen" : "screen and (prefers-color-scheme: dark)";
  return `@media ${media} {
    body { color-scheme: dark; background: #141716; color: #ecf0ed; }
    main { background: #222b27; color: #ecf0ed; border-color: #63dfb8; }
    .stamp { color: #ffc27e; border-color: #765733; }
  }`;
}
