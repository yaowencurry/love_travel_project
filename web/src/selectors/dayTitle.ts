/** 只识别日程生成的完整日期前缀，避开正文中的预约日期。按 UTC 推算星期，保留分隔符和后文。 */
export function syncDayTitle(title: string, iso: string) {
  const prefix = /^(\d{1,2})\s*月\s*(\d{1,2})\s*日（周([一二三四五六日])）(?=[｜|])/;
  const match = title.match(prefix);
  const date = new Date(`${iso}T00:00:00Z`);
  if (!match || !Number.isFinite(date.valueOf()) || !date.toISOString().startsWith(iso)) return title;
  const month = date.getUTCMonth() + 1;
  const day = date.getUTCDate();
  const weekday = "日一二三四五六"[date.getUTCDay()];
  if (Number(match[1]) === month && Number(match[2]) === day && match[3] === weekday) return title;
  const result = title.replace(prefix, `${month} 月 ${day} 日（周${weekday}）`);
  return result.length <= 120 ? result : title;
}
