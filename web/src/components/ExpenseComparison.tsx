import { useEffect, useState } from "react";
import type { AgentSession } from "../types";
import { expenseComparison, type BudgetAmount } from "../selectors/expenseComparison";
import { RemainingBudget } from "./RemainingBudget";

/** 用已结束的旅行日数作为参照，累计额度按分向下取整，最后一天包含所有余分。 */
function BudgetPace({days, limit, remaining}:{days:number; limit:number; remaining:number}) {
  const [elapsed, setElapsed] = useState(0);
  if (days < 2 || !limit) return null;
  const allowance = Math.floor(limit * elapsed / days);
  const difference = limit - remaining - allowance;
  return <details>
    <summary>核对预算使用进度</summary>
    <div className="meta-line">实付含所有预付及未填日期的账目。按天均摊仅供参考。</div>
    <label>已结束天数 <select value={elapsed} onChange={event=>setElapsed(Number(event.target.value))}>
      {Array.from({length:days+1},(_,index)=><option key={index} value={index}>{index} / {days} 天</option>)}
    </select></label>
    <div role="status">同期均摊 {(allowance/100).toFixed(2)} 元，实付{difference === 0 ? "与均摊进度一致" :
      `${difference>0 ? "高于" : "低于"}均摊进度 ${(Math.abs(difference)/100).toFixed(2)} 元`}</div>
  </details>;
}

/** 用户展开对照时再读取已保存的分项预算，收起时取消未完成的请求。 */
export function ExpenseComparison({session, categories}: {session:AgentSession; categories:Record<string,string>}) {
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState<BudgetAmount[]>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    fetch(`/api/plans/${encodeURIComponent(session.id)}/costs`, {signal:controller.signal})
      .then(async response => {
        if (!response.ok) throw new Error();
        const saved: BudgetAmount[] = await response.json();
        if (!controller.signal.aborted) setRows(saved);
      }).catch(() => {if (!controller.signal.aborted) setFailed(true);});
    return () => controller.abort();
  }, [session.id, open]);
  const report = expenseComparison(session.actual_expenses ?? [], rows ?? [], session.trip_request?.budget_cny);
  const money = (cents:number) => `${(Math.abs(cents)/100).toFixed(2)} 元`;
  return <details onToggle={event => {
    setOpen(event.currentTarget.open);
    setRows(undefined);
    setFailed(false);
  }}>
    <summary>对照分项预算</summary>
    <section aria-label="实付与预算对照">
      {report.remaining !== null && <strong>按已记支出，整趟预算{report.remaining < 0 ? "超出" : "剩余"} {money(report.remaining)}</strong>}
      {report.remaining !== null && <RemainingBudget days={session.snapshots.at(-1)?.itinerary ?? []} remaining={report.remaining}/>}
      {report.remaining !== null && <BudgetPace days={session.snapshots.at(-1)?.itinerary.length ?? 0}
        limit={Math.round((session.trip_request?.budget_cny ?? 0)*100)} remaining={report.remaining}/>}
      {failed ? <p>分项预算读取失败，收起再展开可重试。</p> : !rows ? "正在读取分项预算…" :
        report.categories.map(item => <p key={item.category}>
          {categories[item.category]} · 实付 {money(item.spent)}<br/>
          {item.planned === null || item.balance === null ? "未设分项预算" :
            `预算 ${money(item.planned)}，${item.balance < 0 ? "超出" : "还可用"} ${money(item.balance)}`}
        </p>)}
    </section>
  </details>;
}
