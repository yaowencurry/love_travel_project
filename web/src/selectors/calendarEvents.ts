export type CalendarEvent = {name:string; date:string; time:string; location:string};

/** 仅支持有明确北京时间或 UTC 起点的一次性预约，不推断全天事件、浮动时区和重复实例。 */
function startTime(line: string) {
  const match = /^DTSTART(;TZID=Asia\/Shanghai)?:(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})([0-5]\d)(Z)?$/i.exec(line);
  if (!match || Boolean(match[1]) === Boolean(match[8])) return;
  const stamp = `${match[2]}-${match[3]}-${match[4]}T${match[5]}:${match[6]}:${match[7]}`;
  const utc = new Date(stamp + "Z");
  if (!Number.isFinite(utc.getTime()) || utc.toISOString().slice(0,19) !== stamp) return;
  const local = new Date(utc.getTime() + (match[8] ? 8 * 3600000 : 0)).toISOString();
  return {date:local.slice(0,10), time:local.slice(11,16)};
}

/** 两个导入入口共用折行、取消和重复事件过滤。忽略闹钟等嵌套组件。 */
function* singleEvents(text: string) {
  const unfolded = text.replace(/\r?\n[ \t]/g, "");
  if (/^METHOD:CANCEL\s*$/im.test(unfolded)) return;
  for (const event of unfolded.matchAll(/^BEGIN:VEVENT\r?\n([\s\S]*?)^END:VEVENT\r?$/gim)) {
    const block = event[1].split(/^BEGIN:/im)[0];
    if (/^(?:STATUS:CANCELLED|RRULE[;:]|RDATE[;:]|RECURRENCE-ID[;:])/im.test(block)) continue;
    yield block;
  }
}

/** DATE 型事件的 DTEND 不含当天。缺结束日视为单日，不推断带时刻、持续时长或非法日期的范围。 */
export function allDayRanges(text: string) {
  const ranges = [];
  function date(value?: string) {
    if (!value) return;
    const iso = `${value.slice(0,4)}-${value.slice(4,6)}-${value.slice(6)}`;
    const stamp = new Date(iso + "T00:00:00Z");
    if (Number.isFinite(stamp.getTime()) && stamp.toISOString().startsWith(iso)) return stamp;
  }
  for (const block of singleEvents(text)) {
    if (/^DURATION[;:]/im.test(block)) continue;
    const start = date(block.match(/^DTSTART;VALUE=DATE:(\d{8})$/im)?.[1]);
    if (!start) continue;
    const end = date(block.match(/^DTEND;VALUE=DATE:(\d{8})$/im)?.[1]);
    if (!end && /^DTEND[;:]/im.test(block)) continue;
    if (end && end <= start) continue;
    if (end) end.setUTCDate(end.getUTCDate() - 1);
    const name = block.match(/^SUMMARY(?:;[^:\r\n]*)?:(.*)$/im)?.[1].trim() || "全天事件";
    ranges.push({name, startDate:start.toISOString().slice(0,10), endDate:(end ?? start).toISOString().slice(0,10)});
  }
  return ranges;
}

/** 仅取标题、开始时刻和地点，不加载外部附件或执行闹钟。 */
export function calendarEvents(text: string): CalendarEvent[] {
  const results: CalendarEvent[] = [];
  for (const block of singleEvents(text)) {
    const start = startTime(block.match(/^DTSTART[^\r\n]*/im)?.[0] ?? "");
    const decode = (value = "") => value.replace(/\\([nN,;\\])/g, (_, token:string) =>
      token.toLowerCase() === "n" ? " " : token).trim();
    const name = decode(block.match(/^SUMMARY(?:;[^:\r\n]*)?:(.*)$/im)?.[1]);
    const location = decode(block.match(/^LOCATION(?:;[^:\r\n]*)?:(.*)$/im)?.[1]);
    if (start && name) results.push({...start, name, location});
  }
  return results;
}
