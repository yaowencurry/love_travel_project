import type { ChatMessage, DecisionItem } from "../types";

/** 仅格式化本产品发出的整组回答。原文由发送协议维护，历史消息和模型上下文不改写。 */
export function readableMessage(item: Pick<ChatMessage, "role" | "content">) {
  const raw = item.content.trim();
  if (item.role !== "user" || !raw.startsWith("确认当前卡片全部问题：\n- ")) return raw;
  const rows = raw.split("\n").slice(1);
  if (rows.some(line => !/^- [^：]+：.+/.test(line))) return raw;
  // 完整问句后直接接答案，避免把协议分隔符也显示成“？：”。
  return rows.map(line => line.slice(2).replace(/^([^：]+[？?])：/, "$1 ")).join("\n");
}

/** 只处理可读文本结构，模型返回的 HTML 或链接不作为脚本或可执行标记插入。 */
export function textLines(content:string) {
  return content.split(/\r?\n/).map(line=>{
    const heading = /^#{1,4}\s+/.test(line);
    const value = line.replace(/^#{1,4}\s+/, "").replace(/^[-*]\s+/, "• ");
    return {heading, parts:value.split(/(\*\*[^*]+\*\*)/).map(part=>({
      bold:part.startsWith("**")&&part.endsWith("**")&&part.length>4,
      text:part
    }))};
  });
}

/** 历史归档采用字段短名，界面改用问句。原始题名继续参与序列化，避免已答主题匹配失败。 */
const questionLabels = new Map([
  ["餐饮预算口径", "吃饭的花费要算进总预算吗？"],
  ["餐饮预算", "吃饭的花费要算进总预算吗？"],
  ["出行时段偏好", "更倾向工作日还是周末？"],
  ["出行时间", "打算哪天出发，哪天回来？"],
  ["出行人数", "这次几个人一起去？"],
  ["同行人数", "这次几个人一起去？"],
  ["交通方式", "想怎么往返？"],
  ["住宿偏好", "住的地方更看重什么？"],
  ["酒店位置", "想住在哪一带？"],
  ["旅行节奏", "每天想安排得多紧凑？"],
  ["景点组合", "哪些地方想一起去？"],
  ["预算取舍", "预算不够时，优先调整哪一项？"],
  ["出发城市", "从哪座城市出发？"],
  ["出发时间", "打算什么时候出发？"],
  ["出发地点", "从哪里出发？"],
  ["出行天数", "这次打算玩几天？"],
  ["天数", "这次打算玩几天？"],
  ["同行人", "这次和谁一起去？"],
  ["交通", "想怎么往返？"],
  ["住宿", "想住什么样的地方？"],
  ["节奏", "每天想安排得多紧凑？"],
  ["预算范围", "这趟旅行的预算大概是多少？"],
  ["预算金额", "这趟旅行打算花多少钱？"],
  ["人均预算", "每个人这趟旅行最多花多少钱？"],
  ["出发地", "从哪里出发？"],
  ["目的地", "这次想去哪里？"],
  ["出行日期", "打算哪天出发，哪天回来？"],
  ["行程天数", "从出发到回来，一共几天？"],
  ["旅行时长", "这次打算玩几天？"],
  ["人数", "这次几个人一起去？"],
  ["儿童信息", "孩子几岁，身高多少？"],
  ["儿童年龄", "孩子几岁了？"],
  ["儿童身高", "孩子身高多少厘米？"],
  ["预算偏好", "这趟旅行打算花多少钱？"],
  ["预算", "这趟旅行打算花多少钱？"],
  ["总预算", "所有人这趟旅行一共最多花多少钱？"],
  ["预算上限", "这趟旅行最多花多少钱？"],
  ["住宿档位", "想住什么档次的酒店？"],
  ["路线偏好", "更想走哪条路线？"],
  ["游玩强度", "每天想安排得多紧凑？"],
  ["重新规划", "按原要求调整行程吗？"],
  ["最终确认", "按这份安排生成最终行程吗？"],
]);

export function questionLabel(title: string) {
  return questionLabels.get(title.trim()) ?? title;
}

/** 新题优先采用模型给出的具体问句。仅为没有输入提示的已知主题补充示例，未知题不猜答案。 */
const examples: Partial<Record<NonNullable<DecisionItem["topic"]>, string>> = {
  origin: "请输入出发城市",
  destination: "例如，想去杭州和绍兴",
  duration: "例如，玩 3 天",
  travelers: "例如，2 位大人和 1 个孩子",
  child: "例如，6 岁，身高 110 厘米",
  transport: "例如，去程坐高铁，回程坐飞机",
  hotel: "例如，想住在地铁站附近",
  pace: "例如，每天只去两个景点",
  budget: "例如，两个人一共 3000 元",
  budget_tradeoff: "例如，住便宜一些，保留原来的景点",
  meal_budget: "例如，餐费算在总预算里",
};

export function questionCopy(item: DecisionItem) {
  const title = questionLabel(item.title);
  const summary = item.summary?.trim();
  // 题干和说明偶尔只有结尾标点不同。只去掉重复的一句，保留具体约束和模型给出的解释。
  const plain = (text: string) => text.trim().replace(/[？?。]+$/, "");
  const duplicate = summary && [item.title, title].some(label => plain(label) === plain(summary));
  const example = item.topic && examples[item.topic];
  const placeholder = item.input_type === "date_range" ? "也可以写，例如周六上午出发，周日回来"
    : item.placeholder?.trim() || example || "也可以直接写下你的回答";
  return {title, summary: duplicate ? undefined : summary, placeholder};
}
