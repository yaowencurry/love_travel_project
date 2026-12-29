import { useEffect, useState } from "react";
import { Button } from "antd";
import { fetchPlanDetail, fetchRecentPlans } from "../api";
import type { RecentPlan } from "../types";

/** 只在用户展开后查近期摘要，选定来源才读取详情。关掉面板后忽略迟到的结果。 */
export function ReusePacking({current, draft, disabled, append}: {
  current:string; draft:string; disabled:boolean; append:(value:string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [plans, setPlans] = useState<RecentPlan[]>();
  const [source, setSource] = useState("");
  const [items, setItems] = useState<string[]>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!open) return;
    let active = true;
    setFailed(false);
    const load = source ? fetchPlanDetail(source).then(detail => {
      if (active) setItems(detail.session.packing_items ?? []);
    }) : fetchRecentPlans().then(rows => {
      if (active) setPlans(rows.filter(row => row.id !== current && row.stage === "completed"));
    });
    load.catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [open, source, current]);
  // 原清单已校验，无需再次剥离符号。只对新物品去重，保持草稿原文及源清单顺序。
  const lines = draft.split("\n").map(line => line.trim()).filter(Boolean);
  const present = new Set(lines);
  const missing = [...new Set(items)].filter(item => !present.has(item));
  const exceeds = lines.length + missing.length > 100;
  return <details onToggle={event => {
    setOpen(event.currentTarget.open);
    setSource(""); setItems(undefined); setPlans(undefined);
  }}>
    <summary>复用其他行程清单</summary>
    {plans && plans.length > 0 && <select style={{width:"100%"}} aria-label="来源行程" value={source}
      disabled={disabled} onChange={event => {setItems(undefined); setSource(event.target.value);}}>
      <option value="">选择近期已完成行程</option>
      {plans.map(plan => <option key={plan.id} value={plan.id}>{plan.title} · {plan.date_range?.start ?? "日期待定"}</option>)}
    </select>}
    {failed ? <div role="alert">读取失败，请关闭后重新展开。</div> :
      !plans || (source && !items) ? "正在读取…" : !plans.length ? "近期没有其他已完成行程。" :
      items && (!missing.length ? "没有可追加的新物品。" : <>
        <div className="meta-line">{missing.join("、")}</div>
        {exceeds ? "追加后超过 100 件，请先精简草稿。" :
          <Button size="small" disabled={disabled} onClick={() =>
            append([draft, ...missing].filter(Boolean).join("\n"))}>追加 {missing.length} 件到草稿</Button>}
      </>)}
  </details>;
}
