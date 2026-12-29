import type { DecisionAnswer } from "./decisionMessage";

/** 当前标签内按行程和确认卡隔离，只暂存用户主动选择的回答，不保存整份归档。 */
export function draftKey(plan: string, decision: string) {
  return `travel:answers:v1:${JSON.stringify([plan, decision])}`;
}

function isAnswer(value: unknown): value is DecisionAnswer {
  if (!value || typeof value !== "object" || !("custom" in value) || typeof value.custom !== "string") return false;
  if ("selected" in value && typeof value.selected !== "string") return false;
  if ("selectedOptions" in value && (!Array.isArray(value.selectedOptions) ||
    !value.selectedOptions.every(option => typeof option === "string"))) return false;
  if (!("dateRange" in value)) return true;
  const range = value.dateRange;
  if (!range || typeof range !== "object") return false;
  return Object.entries(range).every(([key, field]) => {
    if (key === "startDate" || key === "endDate") return typeof field === "string" && /^\d{4}-\d{2}-\d{2}$/.test(field);
    return (key === "startPeriod" || key === "endPeriod") && (field === "morning" || field === "afternoon");
  });
}

/** 仅恢复本题组仍存在的字段。浏览器禁用存储或旧草稿损坏时不干扰正常填答。 */
export function readDraft(key: string, ids: string[]): Record<string, DecisionAnswer> {
  try {
    return parseDraft(sessionStorage.getItem(key), ids);
  } catch {
    return {};
  }
}

/** 刷新恢复和单题回退共用同一份字段校验，不将已移除的问题重新放入答案。 */
export function parseDraft(text: string | null, ids: string[]): Record<string, DecisionAnswer> {
  try {
    const saved: unknown = JSON.parse(text ?? "null");
    if (!saved || typeof saved !== "object" || Array.isArray(saved)) return {};
    const answers: Record<string, DecisionAnswer> = {};
    for (const [id, answer] of Object.entries(saved)) {
      if (ids.includes(id) && isAnswer(answer)) answers[id] = answer;
    }
    return answers;
  } catch {
    return {};
  }
}

/** 清除失败不能把服务端已接受的回答误报为发送失败。 */
export function clearDraft(key: string) {
  try {
    sessionStorage.removeItem(key);
    return true;
  } catch {
    return false;
  }
}
