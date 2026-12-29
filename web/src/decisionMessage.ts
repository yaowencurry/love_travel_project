import type { DecisionCard, DecisionItem } from "./types";

export interface DecisionAnswer {
  selected?: string;
  selectedOptions?: string[];
  custom: string;
  dateRange?: DateRangeAnswer;
  // 仅真实勾选时随本题提交。直接追问和后续决策不能继承外部查询授权。
  researchScope?: "public" | "rates";
}

export interface DateRangeAnswer {
  startDate?: string;
  startPeriod?: "morning" | "afternoon";
  endDate?: string;
  endPeriod?: "morning" | "afternoon";
}

export function normalizeDecisionItems(decision: DecisionCard): DecisionItem[] {
  if (decision.decision_items?.length) {
    return decision.decision_items.map(factualItem);
  }
  return [
    {
      id: `${decision.id}-fallback`,
      title: decision.title,
      summary: decision.summary,
      recommended_option: decision.recommended_action,
      options: decision.options
    }
  ].map(factualItem);
}

/** 兼容旧版归档及重放的事件。原题名和 ID 必须保留，以便提交时精确关联问题。 */
export function isOriginQuestion(title: string) {
  return /出发(?:城市|地|位置|站|点|的城市)|从哪(?:座城市|个城市|儿|里)?出发/.test(title);
}

function factualItem(item: DecisionItem): DecisionItem {
  // 新问题已按模型声明的题型校验，只有老卡片需要兼容旧标题。
  if (item.topic) return item;
  if (isOriginQuestion(item.title)) return {...item, recommended_option:"", options:[],
    selection_mode:"single", input_type:"text", placeholder:"请输入出发城市"};
  if (/人数|几人同行|儿童信息|儿童票档|年龄|身高|几岁|多大/.test(item.title)) return {...item,recommended_option:""};
  return item;
}

export function normalizeItemOptions(item: DecisionItem) {
  const rawOptions = item.options.length ? item.options : [item.recommended_option];
  return Array.from(new Set(rawOptions.map((option) => option.trim()).filter(isActionableOption)));
}

export function resolveDecisionAnswer(item: DecisionItem, answer?: DecisionAnswer) {
  const custom = answer?.custom.trim();
  if (custom) {
    return custom;
  }
  return answer?.selected?.trim() || normalizeItemOptions(item)[0] || item.recommended_option;
}

export function resolveExplicitDecisionAnswer(answer?: DecisionAnswer) {
  const custom = answer?.custom.trim();
  if (custom) {
    return custom;
  }
  // 正在编辑区间时只认当前日历值，防止不完整或倒序日期回退到旧选项。
  if (answer?.dateRange) return formatDateRangeAnswer(answer.dateRange);
  const selectedOptions = answer?.selectedOptions?.map((option) => option.trim()).filter(Boolean) ?? [];
  if (selectedOptions.length) {
    return selectedOptions.join("、");
  }
  return answer?.selected?.trim() || "";
}

/** DatePicker 输出固定宽度的本地公历日期，比较日期及半日无需时区转换。 */
export function reversedDateRange(value?: DateRangeAnswer) {
  if (!value?.startDate || !value.endDate) return false;
  return value.endDate < value.startDate ||
    (value.endDate === value.startDate && value.startPeriod === "afternoon" && value.endPeriod === "morning");
}

/** 只转换完整的日期和半日区间。若有其他旅行偏好或日期无法按公历还原，保留原文交给模型。 */
export function pastedDateRange(text: string): DateRangeAnswer | undefined {
  const pieces = text.trim().split(/\s*[至到~～—-]\s*(?=\d{4}[年-])/);
  if (pieces.length !== 2) return;
  function endpoint(value: string) {
    const match = /^(\d{4})(?:年(\d{1,2})月(\d{1,2})日|-(\d{1,2})-(\d{1,2}))\s*(上午|下午)$/.exec(value);
    if (!match) return;
    const date = [match[1], (match[2] ?? match[4]).padStart(2,"0"), (match[3] ?? match[5]).padStart(2,"0")].join("-");
    const parsed = new Date(date + "T00:00:00Z");
    if (!Number.isFinite(parsed.valueOf()) || !parsed.toISOString().startsWith(date)) return;
    return {date, period: match[6] === "上午" ? "morning" as const : "afternoon" as const};
  }
  const start = endpoint(pieces[0]);
  const end = endpoint(pieces[1]);
  if (!start || !end) return;
  const result = {startDate:start.date, startPeriod:start.period, endDate:end.date, endPeriod:end.period};
  return reversedDateRange(result) ? undefined : result;
}

export function formatDateRangeAnswer(value: DateRangeAnswer) {
  if (reversedDateRange(value)) return "";
  if (!value.startDate || !value.endDate || !value.startPeriod || !value.endPeriod) {
    return "";
  }
  return `${value.startDate} ${periodLabel(value.startPeriod)} - ${value.endDate} ${periodLabel(value.endPeriod)}`;
}

function periodLabel(period: "morning" | "afternoon") {
  return period === "morning" ? "上午" : "下午";
}

export function findFirstUnansweredDecisionIndex(items: DecisionItem[], answers: Record<string, DecisionAnswer>) {
  return items.findIndex((item) => !resolveExplicitDecisionAnswer(answers[item.id]));
}

export function isActionableOption(option: string) {
  if (!option) {
    return false;
  }
  // 日期和交通等组合答案常用逗号分隔。只过滤完整说明句和过长文字，保留紧凑组合。
  const descriptionPunctuation = /[。；;！？!?\r\n]|\.(?!\d)/;
  return option.length <= 24 && !descriptionPunctuation.test(option);
}

export function buildDecisionCardMessage(items: DecisionItem[], answers: Record<string, DecisionAnswer>, preference?: string) {
  const lines = items.map((item) => `- ${item.title}：${resolveExplicitDecisionAnswer(answers[item.id])}`);
  // 只带入用户明确点选的方案名。问题答案仍按用户填写的原文发送。
  if (preference) lines.push(`- 方案偏好：${preference.replace(/[\r\n]+/g, " ")}`);
  return `确认当前卡片全部问题：\n${lines.join("\n")}`;
}

/** 可选的方案偏好只属于当前问题组。与模型的题号隔离，不能计作必答题。 */
export function preferenceKey(items: DecisionItem[]) {
  let key = "travel:preferred-plan";
  while (items.some(item => item.id === key)) key += "_";
  return key;
}
