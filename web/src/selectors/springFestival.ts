import dayjs from "dayjs";
import type { ChatMessage } from "../types";
import type { DateRangeAnswer } from "../decisionMessage";
import { firstOfLunarYear } from "./lunarCalendar.ts";

export interface FestivalHint {
  first: string;
  days?: number;
}

/** 优先取唯一明确的游玩时长，避免把“提前 2 天订票”或分城天数当作整趟行程。 */
function requestedDays(text: string) {
  const counts = [...text.matchAll(/(?<![\d一二两三四五六七八九十])(\d{1,2}|[一二两三四五六七八九十])\s*(?:天(?!前|后|气)|日游)/g)];
  const explicit = counts.filter(match => /(?:玩|共|行程|改成|改为|^)\s*$/.test(text.slice(0, match.index)));
  // “过年去云南 5 天”可以省略“玩”，但不在多段行程、请假或序号里猜测。
  const candidates = explicit.length ? explicit : counts.filter(match =>
    /(?:过年|春节|除夕|大年初.)[，,\s]*(?:想)?(?:去|到)?[\p{Script=Han}]{0,6}\s*$/u.test(text.slice(0, match.index))
    && !/(第|提前|请假|住|推迟|延后)\s*$/.test(text.slice(0, match.index)));
  if (candidates.length !== 1) return;
  const raw = candidates[0][1];
  const days = Number(raw) || "零一二三四五六七八九十".indexOf(raw.replace("两", "二"));
  return days >= 1 && days <= 30 ? days : undefined;
}

/** 仅决定建议和首次展示的月份。既不生成答案，也不从助手给出的示例推断出发日期。 */
export function festivalHint(messages: ChatMessage[], today = dayjs().format("YYYY-MM-DD")): FestivalHint | undefined {
  const requests = messages.filter(message => message.role === "user").map(message => message.content.trim()).reverse();
  const request = requests.find(text => /过年|春节|除夕|大年初/.test(text));
  if (!request || /不.{0,3}(过年|春节|除夕)|错开|避开/.test(request)) return;
  const year = request.match(/(20\d{2})\s*年?/)?.[1];
  // 正月初七前仍定位本次春节，已过去的快捷出发日由选项层过滤。
  const current = dayjs(today).year();
  const years = year ? [Number(year)] : request.includes("明年") ? [current + 1] : [current, current + 1];
  const first = years.map(firstOfLunarYear).find(date => date && dayjs(date).add(6, "day").format("YYYY-MM-DD") >= today);
  if (!first) return;
  const days = requests.map(requestedDays).find(count => count !== undefined);
  return {first, days};
}

/** 点击后才填本题。若天数未定，留空返程让用户选，绝不把旧返程拼到新出发日上。 */
export function festivalOptions(hint: FestivalHint, today = dayjs().format("YYYY-MM-DD")) {
  return [-1, 0].map(offset => {
    const start = dayjs(hint.first).add(offset, "day");
    const startDate = start.format("YYYY-MM-DD");
    const end = hint.days ? start.add(hint.days - 1, "day") : undefined;
    const dates = start.format("M/D") + (end && hint.days !== 1 ? "–" + end.format("M/D") : "");
    return {name: offset === 0 ? "初一" : "除夕", dates, startDate, endDate: end?.format("YYYY-MM-DD")};
  }).filter(option => option.startDate >= today);
}

/** 保留手动选择的上午、下午。单日游不能出现下午出发、同日上午返回。 */
export function applyFestivalDates(value: DateRangeAnswer, option: ReturnType<typeof festivalOptions>[number]): DateRangeAnswer {
  const {startDate, endDate} = option;
  const sameAfternoon = startDate === endDate && value.startPeriod === "afternoon";
  return {...value, startDate, endDate, endPeriod: sameAfternoon ? "afternoon" : value.endPeriod};
}
