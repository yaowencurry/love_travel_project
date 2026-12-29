/** 每个工具只处理用户明确填入的字段，不推断原草稿中的行程或替用户确认。 */
type Preview = { text: string; issue?: never } | { issue: string; text?: never };
export type Tool = { name: string; fields: string[]; preview: (values: string[]) => Preview };
const lines = (value: string) => value.split("\n").map(line => line.trim()).filter(Boolean);
const count = (value: string) => /^\d+$/.test(value) && Number.isSafeInteger(+value) ? +value : NaN;

/** 保留回访同一城市的顺序。零晚表示当天经过，不能在汇总时漏掉。 */
function stays([source]: string[]): Preview {
  let total = 0;
  const parts = [];
  for (const row of lines(source)) {
    const match = row.match(/^(.+?)\s+(\d+)$/);
    if (!match || !Number.isSafeInteger(total += count(match[2]))) return {issue:"每行填写城市和非负整数晚数"};
    parts.push(`${match[1]} ${+match[2]} 晚`);
  }
  return parts.length ? {text:`停留顺序：${parts.join(" → ")}，共 ${total} 晚。`} : {issue:"请填写停留城市"};
}

/** 固定费用按全团算一次，日常费用按人天算。以分做乘加，避免浮点尾差。 */
function budget([people,days,fixed,daily]: string[]): Preview {
  if (!(count(people)>0 && count(days)>0)) return {issue:"人数和天数应为正整数"};
  const cents = (value: string) => /^\d+(\.\d{1,2})?$/.test(value) ? Math.round(+value*100) : NaN;
  const total = cents(fixed) + cents(daily)*+people*+days;
  if (!Number.isSafeInteger(total) || total > 1e14) return {issue:"请检查金额范围，最多两位小数"};
  return {text:`${people} 人 ${days} 天，固定费用共 ${fixed} 元，另按每人每天 ${daily} 元，总预算 ${total/100} 元。`};
}

/** 只允许日内时间段，不能把输反的时间解释成通宵。 */
function hours([start,end,rest]: string[]): Preview {
  const minutes = (time: string) => /^([01]\d|2[0-3]):[0-5]\d$/.test(time) ? +time.slice(0,2)*60 + +time.slice(3) : NaN;
  const span = minutes(end)-minutes(start);
  if (!(span>0)) return {issue:"结束时间须晚于同日开始时间"};
  const free = span-count(rest);
  if (!(free>0)) return {issue:"休息分钟应为整数并留出游玩时间"};
  return {text:`每天 ${start}–${end} 安排活动，留 ${rest} 分钟休息，最多可玩 ${Math.floor(free/60)} 小时 ${free%60} 分。`};
}

/** 仅去掉完全相同的条目，近似地名保留给用户判断。 */
function places([yes,no]: string[]): Preview {
  const include = new Set(lines(yes));
  const avoid = new Set(lines(no));
  const conflicts = [...include].filter(name=>avoid.has(name));
  if (conflicts.length) return {issue:`地点冲突：${conflicts.join("、")}`};
  const text = [include.size ? `必去：${[...include].join("、")}` : "",avoid.size ? `避开：${[...avoid].join("、")}` : ""].filter(Boolean).join("；");
  return text ? {text:text+"。"} : {issue:"请填写至少一个地点"};
}

/** 按自然日取交集，首尾都算一天。姓名只用于本地核对，不进入规划要求。 */
function dates([source]: string[]): Preview {
  let start = "", end = "9999-12-31";
  const rows = lines(source);
  const valid = (day: string) => /^\d{4}-\d\d-\d\d$/.test(day) && Number.isFinite(Date.parse(day)) && new Date(day).toISOString().startsWith(day);
  if (rows.length<2) return {issue:"请填写至少两位同行人"};
  for (const row of rows) {
    const [,from,to,...extra] = row.split(/\s+/);
    if (extra.length || !valid(from) || !valid(to) || from>to) return {issue:`请核对日期和格式：${row}`};
    if (from>start) start=from;
    if (to<end) end=to;
  }
  return start>end ? {issue:"没有共同出行日"} : {text:`共同可出行日期：${start} 至 ${end}，共 ${(Date.parse(end)-Date.parse(start))/86400000+1} 天。`};
}

export const requestTools: Tool[] = [
  {name:"多城住宿",fields:["每行一站，例如 杭州 2（晚数，途经填 0）"],preview:stays},
  {name:"旅行预算",fields:["人数","天数","全团固定费用（元）","每人每天开销（元）"],preview:budget},
  {name:"每日可玩时间",fields:["开始时间","结束时间","休息分钟"],preview:hours},
  {name:"地点取舍",fields:["必去，每行一处","避开，每行一处"],preview:places},
  {name:"同行日期",fields:["每行一人，例如 小林 2027-01-01 2027-01-03"],preview:dates},
];
