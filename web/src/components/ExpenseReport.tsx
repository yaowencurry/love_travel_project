import { useState } from "react";
import { Button } from "antd";
import type { ActualExpense } from "../types";
import { downloadText } from "../downloadText";

/** 报销单默认空选。按原始序号区分同名交易，账本发生变化时由父组件重置选择。 */
export function ExpenseReport({entries, categories}: {entries: ActualExpense[]; categories: Record<string,string>}) {
  const [selected, setSelected] = useState<number[]>([]);
  const [cap,setCap] = useState("");
  const rows = entries.filter((_, index) => selected.includes(index));
  // 预览与下载共用同一组明细和整数分合计，避免混入未勾选的私人支出。
  const total = rows.reduce((sum, row) => sum + row.cents, 0);
  const summary = `已选 ${rows.length} 笔 · 合计 ${(total / 100).toFixed(2)} 元`;
  // 上限适用于整张单据，仅试算、不更改原始发票金额。空值与明确填写零元分开处理。
  const valid = !cap.trim() || /^\d{1,9}(\.\d{1,2})?$/.test(cap.trim());
  const covered = valid ? Math.min(total,Math.round(Number(cap)*100)) : 0;
  const estimate = !cap.trim() ? "" : valid ? `按整单上限试算可报 ${(covered/100).toFixed(2)} 元，自付 ${((total-covered)/100).toFixed(2)} 元` : "请填写非负上限，最多两位小数。";
  function line(row: ActualExpense) {
    return `${row.spent_on || "未填日期"} · ${categories[row.category]} · ${row.label} · ${(row.cents / 100).toFixed(2)} 元`;
  }
  return <details>
    <summary>整理报销明细</summary>
    {/* 仅在用户主动全选后纳入全部记录，清空不影响整单上限。 */}
    <Button size="small" disabled={rows.length === entries.length}
      onClick={() => setSelected(entries.map((_, index) => index))}>全选报销明细</Button>
    <Button size="small" disabled={!rows.length} onClick={() => setSelected([])}>清空报销选择</Button>
    <div className="meta-line">仅下载勾选项，账本更新后需重选。明细不能代替发票。</div>
    {entries.map((row, index) => <div key={index} style={{overflowWrap:"anywhere"}}>
      <label><input type="checkbox" checked={selected.includes(index)}
        onChange={event => setSelected(event.target.checked
          ? [...selected, index] : selected.filter(value => value !== index))}/> {line(row)}</label>
    </div>)}
    <label>整单报销上限 <input size={9} inputMode="decimal" placeholder="可选" value={cap} onChange={event=>setCap(event.target.value)}/> 元</label>
    <div role="status">{summary}<div>{estimate}</div></div>
    <Button size="small" disabled={!rows.length || !valid} onClick={() =>
      downloadText("旅行报销明细.txt", ["旅行报销明细", ...rows.map(line), summary,estimate].filter(Boolean).join("\n"))}>下载报销明细</Button>
  </details>;
}
