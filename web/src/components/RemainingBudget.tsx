import { useState } from "react";
import { divideCents } from "../selectors/budgetSplit";
import type { DayPlan } from "../types";

/** 只分配扣除实付和预留后的余额，不假设尚未支付的各项报价都会发生。 */
export function RemainingBudget({days, remaining}: {days: DayPlan[]; remaining:number}) {
  const [start, setStart] = useState(days[0]?.day);
  const [reserve, setReserve] = useState("");
  const [first,setFirst] = useState("");
  const selected = days.filter(day => day.day >= start);
  if (!selected.length || remaining < 0) return null;
  const match = /^(\d{1,9})(?:\.(\d{1,2}))?$/.exec(reserve.trim() || "0");
  const available = remaining - (match ? Number(match[1])*100 + Number((match[2] ?? "").padEnd(2,"0")) : 0);
  // 单独安排首日后，余分从次日开始分配。只剩一天时全部余额都给当天。
  const fixed = selected.length>1 && !!first.trim();
  const valid = !fixed || /^\d{1,9}(?:\.\d{1,2})?$/.test(first.trim());
  const firstCents = fixed && valid ? Math.round(Number(first)*100) : 0;
  const rest = available-firstCents;
  const {base, extra} = divideCents(Math.max(0,rest), selected.length-Number(fixed));
  return <details>
    <summary>安排剩余日预算</summary>
    <div className="meta-line">从选中当天起均分，余分优先给前几天。只试算，不修改账本。</div>
    <label>从哪天开始 <select value={start} onChange={event=>{setStart(Number(event.target.value));setFirst("");}}>
      {days.map(day => <option key={day.day} value={day.day}>第 {day.day} 天</option>)}
    </select></label>
    <div><label>预留待付金额 <input inputMode="decimal" size={9} placeholder="0" value={reserve}
      onChange={event=>setReserve(event.target.value)}/> 元</label></div>
    {selected.length>1 && <div><label>首日单独安排 <input size={9} inputMode="decimal" value={first} placeholder="默认均分"
      onChange={event=>setFirst(event.target.value)}/> 元</label></div>}
    <div role="status">{!match || !valid ? "请填写非负金额，最多两位小数。" :
      rest < 0 ? `预留后还差 ${(-rest/100).toFixed(2)} 元` :
      selected.map((day,index) => <div key={day.day}>
        第 {day.day} 天 · {((fixed && index===0 ? firstCents : base + Number(index-Number(fixed)<extra))/100).toFixed(2)} 元
      </div>)}</div>
  </details>;
}
