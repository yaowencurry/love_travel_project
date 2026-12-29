import { useEffect, useState } from "react";
import type { PlanDetail, RecentPlan } from "../types";
import { compareDays } from "../selectors/compareDays";
import { downloadText } from "../downloadText";
import { compareBudgets, expenses, type BudgetAmount } from "../selectors/expenseComparison";

/** 独立展开才请求两份报价。任一接口失败都不影响日程对照，也不拿缺失数据参与计算。 */
function CompareBudgets({first, second}: {first:string; second:string}) {
  const [open, setOpen] = useState(false);
  const [result, setResult] = useState<ReturnType<typeof compareBudgets>>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    async function load(id: string): Promise<BudgetAmount[]> {
      const response = await fetch(`/api/plans/${encodeURIComponent(id)}/costs`, {signal:controller.signal});
      if (!response.ok) throw new Error();
      return response.json();
    }
    Promise.all([load(first), load(second)]).then(([left,right]) => {
      if (!controller.signal.aborted) setResult(compareBudgets(left,right));
    }).catch(() => {if (!controller.signal.aborted) setFailed(true);});
    return () => controller.abort();
  }, [open, first, second]);
  const amount = (value:number | null) => value === null ? "待补充" : `${(Math.abs(value)/100).toFixed(2)} 元`;
  return <details onToggle={event => {
    setOpen(event.currentTarget.open); setResult(undefined); setFailed(false);
  }}>
    <summary>比较分项预算</summary>
    {failed ? "预算读取失败，请收起后重试。" : !result ? "正在读取…" : <>
      <p>{!result.comparable ? "没有双方都已填价的分类。" :
        `仅比较双方已填价的 ${result.comparable} 项，对照比基准${result.delta === 0 ? "无差额" :
          (result.delta > 0 ? "多 " : "少 ") + amount(result.delta)}。`}</p>
      {result.rows.map(row => <div key={row.category}>
        {expenses[row.category] ?? row.category} · {amount(row.before)} → {amount(row.after)}
      </div>)}
    </>}
  </details>;
}

/** 只有明确选中两份已完成行程才读详情。切换对象、关闭面板时取消前一组请求。 */
export function ComparePlans({plans}: {plans: RecentPlan[]}) {
  const [first, setFirst] = useState("");
  const [second, setSecond] = useState("");
  const [result, setResult] = useState<ReturnType<typeof compareDays>>();
  const [error, setError] = useState(false);
  const [attempt,setAttempt] = useState(0);
  const [query,setQuery] = useState("");
  // 更新任一方案时丢弃上一组差异，避免误下载旧结果。
  function reset() {
    setQuery("");
    setResult(undefined);
    setError(false);
  }
  const completed = plans.filter(plan => plan.stage === "completed");
  useEffect(() => {
    if (!first || !second) return;
    const controller = new AbortController();
    async function read(id: string) {
      const response = await fetch(`/api/plans/${encodeURIComponent(id)}`, {signal:controller.signal});
      if (!response.ok) throw new Error();
      const detail: PlanDetail = await response.json();
      if (!detail.session.snapshots.length) throw new Error();
      return detail.session;
    }
    Promise.all([read(first), read(second)]).then(([left,right]) => {
      if (!controller.signal.aborted) setResult(compareDays(left,right));
    }).catch(() => { if (!controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [first,second,attempt]);
  if (completed.length < 2) return plans.length > 0 ?
    <div className="meta-line">比较日程至少需要两份已完成行程，当前 {completed.length} 份。</div> : null;
  // 搜索及下载只取已呈现的差异行，不引入账本、分项预算或本机备注。
  const term = query.trim().toLocaleLowerCase();
  const visible = result?.filter(row=>[row.label,row.before,row.after].some(value=>value?.toLocaleLowerCase().includes(term))) ?? [];
  function selector(label: string, current: string, other: string, update: (id:string) => void) {
    return <div><label>{label} <select style={{maxWidth:"72%"}} value={current}
      onChange={event => {reset();update(event.target.value);}}>
      <option value="">选择已完成行程</option>
      {completed.map(plan => <option key={plan.id} value={plan.id} disabled={plan.id === other}>
        {plan.title} · {plan.date_range?.start ?? "日期待定"}
      </option>)}
    </select></label></div>;
  }
  return <details onToggle={event => {
    if (!event.currentTarget.open) {setFirst("");setSecond("");reset();}
  }}>
    <summary>比较两份日程</summary>
    <p className="meta-line">按行程日对照日期、标题、活动、地点名称、离开时间和预订记录。预算可单独比较。</p>
    {selector("基准行程",first,second,setFirst)}
    {selector("对照行程",second,first,setSecond)}
    {first && second && <button type="button" onClick={()=>{
      reset();
      setFirst(second);
      setSecond(first);
    }}>交换基准和对照</button>}
    {first && second && <CompareBudgets key={JSON.stringify([first,second])} first={first} second={second}/>}
    {first && second && <section aria-label="日程差异" aria-live="polite" style={{overflowWrap:"anywhere",whiteSpace:"pre-wrap"}}>
      {!!result?.length && <>
        <input type="search" aria-label="筛选日程差异" placeholder="筛选日程差异" value={query}
          onChange={event=>setQuery(event.target.value)}/>
        <button type="button" disabled={!visible.length} onClick={()=>downloadText("日程差异.txt",
          visible.map(row=>`${row.label}\n基准 · ${row.before || "未安排"}\n对照 · ${row.after || "未安排"}`).join("\n\n"))}>下载日程差异</button>
        <div className="meta-line">仅下载当前显示的 {visible.length} 项，可能包含预订信息。</div>
      </>}
      {error ? <>读取失败。<button type="button" onClick={()=>{reset();setAttempt(value=>value+1);}}>重新比较</button></> :
        !result ? "正在比较…" : !result.length
        ? "两份日程的展示内容相同" : !visible.length ? "没有匹配的差异" : visible.map(row => <div key={row.label}>
          <strong>{row.label}</strong>
          <p>基准 · {row.before || "未安排"}</p><p>对照 · {row.after || "未安排"}</p>
        </div>)}
    </section>}
  </details>;
}
