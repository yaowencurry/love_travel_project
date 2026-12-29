import type { ActualExpense } from "../types";

/** 同日同金额只提示核对。没有日期时要求用途和类别同时相同，避免把不同日的常规消费都报出来。 */
export function ExpenseReview({entries, date, category, label, cents, editing}: {
  entries: ActualExpense[]; date: string; category: string; label: string; cents: number; editing?: number;
}) {
  if (!cents || !label.trim()) return null;
  const matches = entries.filter((entry,index) => {
    if (index === editing || entry.cents !== cents) return false;
    if (date) return date === entry.spent_on;
    return !entry.spent_on && entry.category === category && entry.label === label.trim();
  });
  if (!matches.length) return null;
  return <div role="status" aria-label="重复支出核对">
    {date || "未填日期的记录中"}已有 {matches.length} 笔同金额支出，{matches.slice(0,3).map(item => item.label).join("、")}
    {matches.length > 3 ? "等" : ""}。请核对是否重复，确有多笔可继续保存。
  </div>;
}
