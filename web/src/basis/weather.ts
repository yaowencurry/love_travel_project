import type { WeatherContext, WeatherDay, WeatherWindow } from "../types";

/** 预览接口是独立的网络边界。跳过损坏的时段记录，不让它影响其他规划规则。 */
function validWindow(row: unknown): row is WeatherWindow {
  return !!row && typeof row === "object" &&
    "period" in row && typeof row.period === "string" &&
    "condition" in row && typeof row.condition === "string" &&
    "low" in row && typeof row.low === "number" &&
    "high" in row && typeof row.high === "number" && row.low <= row.high &&
    "risks" in row && Array.isArray(row.risks) && row.risks.every(v => typeof v === "string") &&
    (!("rain_percent" in row) || row.rain_percent == null ||
      typeof row.rain_percent === "number" && row.rain_percent >= 0 && row.rain_percent <= 100) &&
    (!("wind_kmh" in row) || row.wind_kmh == null || typeof row.wind_kmh === "number");
}
function validDay(day: unknown): day is WeatherDay {
  return !!day && typeof day === "object" && "day" in day && typeof day.day === "string" &&
    (!("city" in day) || typeof day.city === "string") &&
    (!("timezone" in day) || day.timezone == null || typeof day.timezone === "string") &&
    "advice" in day && typeof day.advice === "string" && "windows" in day &&
    Array.isArray(day.windows) && day.windows.length > 0 && day.windows.every(validWindow);
}
export function previewWeather(value: unknown): WeatherContext | undefined {
  if (!value || typeof value !== "object" ||
    !("destination" in value) || typeof value.destination !== "string" ||
    !("summary" in value) || typeof value.summary !== "string" ||
    !("family_advice" in value) || typeof value.family_advice !== "string" ||
    !("source" in value) || !["open_meteo","unavailable"].includes(String(value.source)) ||
    !("days" in value) || !Array.isArray(value.days) || !value.days.every(validDay) ||
    !("missing_dates" in value) || !Array.isArray(value.missing_dates) ||
    !value.missing_dates.every(v => typeof v === "string")) return;
  return {
    destination: value.destination, summary: value.summary, family_advice: value.family_advice,
    source: String(value.source), days: value.days, missing_dates: value.missing_dates,
    route: "route" in value && Array.isArray(value.route) && value.route.every(item => typeof item === "string")
      ? value.route : undefined,
    fetched_at: "fetched_at" in value && typeof value.fetched_at === "string" ? value.fetched_at : null,
    rain_risk: "rain_risk" in value && typeof value.rain_risk === "string" ? value.rain_risk : "unknown",
    comfort_level: "comfort_level" in value && typeof value.comfort_level === "string" ? value.comfort_level : "unknown",
  };
}
