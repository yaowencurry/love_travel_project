import { useState } from "react";
import type { ActualExpense } from "../types";
import { settlement } from "../selectors/budgetSplit";
import { downloadText } from "../downloadText";

/** 使用原账本序号关联垫付人，排除私人支出时不挪动其余记录。人数或版本变化时由父级重建。 */
export function ExpenseSettlement({entries, excluded, due}: {
  entries:ActualExpense[]; excluded:Set<number>; due:number[] | null;
}) {
  const [payers, setPayers] = useState<Record<number, number>>({});
  // 暂时不可计算时隐藏整块试算，不沿用上一次金额，也不清空垫付人。
  const paid = due?.map(() => 0) ?? [];
  const selected = entries.flatMap((entry, index) => excluded.has(index) ? [] : [{entry,index}]);
  for (const {entry, index} of selected) {
    if (due && payers[index] >= 0) paid[payers[index]] += entry.cents;
  }
  const transfers = due ? settlement(due, paid) : null;
  // 预览与下载使用同一组净额。只保留成员序号和金额，不带用途、私人明细或订单信息。
  const lines = transfers?.map(item => `第 ${item.from + 1} 人付给第 ${item.to + 1} 人 ${(item.cents / 100).toFixed(2)} 元`);
  return <details hidden={!due}>
    <summary>核对垫付结算</summary>
    <div className="meta-line">每笔选一位垫付人。仅本次试算，调整人数后需重选，不会发起转账。</div>
    {selected.map(({entry, index}) => <div key={index}>
      <label>#{index + 1} · {entry.spent_on || "未填日期"} · {entry.label} · {(entry.cents / 100).toFixed(2)} 元 <select aria-label={`${entry.label}的垫付人`}
        value={payers[index] ?? -1} onChange={event => setPayers({...payers, [index]:Number(event.target.value)})}>
        <option value={-1}>选择垫付人</option>
        {due?.map((_, person) => <option key={person} value={person}>第 {person + 1} 人</option>)}
      </select></label>
    </div>)}
    <div role="status">{!transfers ? "请选择每笔共同支出的垫付人。" : !transfers.length ? "已结清，无需转账。"
      : lines?.map(line => <div key={line}>{line}</div>)}</div>
    {/* 空转账列表表示已结清，尚未选齐垫付人时才禁止下载。 */}
    {due && lines && <button type="button" onClick={()=>downloadText("结算单.txt",
      ["共同支出结算试算（未转账）", ...due.map((amount,index)=>
        `第 ${index+1} 人 · 应付 ${(amount/100).toFixed(2)} 元 · 已垫 ${(paid[index]/100).toFixed(2)} 元`), ...(lines.length ? lines : ["已结清"])].join("\n"))}>下载结算单</button>}
  </details>;
}
