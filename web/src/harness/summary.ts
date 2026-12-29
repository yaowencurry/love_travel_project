import type {Check} from "./Checks";

/** 单项直接显示原因，多项保留数量。有修正时优先展示第一条修正标题，
 * 不把“提示”或“可调整”误写成已经修正，也不在只读历史里承诺可编辑。 */
export function checkSummary(items: Check[], canEdit: boolean) {
  const issue = items.find(item => item.level === "corrected");
  const single = items.length === 1;
  const title = (issue ?? (single ? items[0] : undefined))?.title.trim();
  const count = !single || !title ? items.length + " 项" : "";
  const editable = canEdit && items.some(item => item.intervention);
  const parts = [issue ? "已修正" : "核对记录", title, count, editable ? "可调整" : ""];
  return {text: parts.filter(Boolean).join(" · "), corrected: !!issue};
}
