import { useState } from "react";
import { Button, Input } from "antd";
import { expenseSum } from "../selectors/expenseSum";

/** 单价沿用账本的精度限制，按整数分计算房晚，合计超出预算单项上限时不允许应用。 */
export function RoomBudget({busy,apply}:{busy:boolean; apply:(amount:number)=>void}) {
  const [price,setPrice] = useState("");
  const [rooms,setRooms] = useState("1");
  const [nights,setNights] = useState("");
  const unit = expenseSum(price).amount;
  const total = unit !== undefined && /^[1-9]\d{0,2}$/.test(rooms) && /^[1-9]\d{0,2}$/.test(nights)
    ? Math.round(unit*100)*Number(rooms)*Number(nights) : NaN;
  const valid = Number.isSafeInteger(total) && total<=10000000000;
  return <details>
    <summary>按房晚计算住宿</summary>
    <div className="meta-line">适用于相同含税单价，仅替换住宿预算草稿。</div>
    <label>每间每晚 <input size={9} inputMode="decimal" value={price} onChange={event=>setPrice(event.target.value)}/> 元</label>
    <div><label>房间数 <input size={4} inputMode="numeric" value={rooms} onChange={event=>setRooms(event.target.value)}/></label>
      <label>入住晚数 <input size={4} inputMode="numeric" value={nights} onChange={event=>setNights(event.target.value)}/></label></div>
    <div role="status">{valid ? `共 ${Number(rooms)*Number(nights)} 房晚 · ${(total/100).toFixed(2)} 元`
      : price && rooms && nights && "请核对单价和数量，房间及晚数限 1 至 999，合计不超过一亿元。"}</div>
    <Button size="small" disabled={!valid || busy} onClick={()=>apply(total/100)}>采用住宿总价</Button>
  </details>;
}

/** 只将合计写入预算草稿。餐饮已有逐餐明细，排除该项以免替换门店和人数。 */
export function ExpenseSum({categories, busy, onApply}: {
  categories: Record<string, string>;
  busy: boolean;
  onApply: (category: string, amount: number) => void;
}) {
  const [category, setCategory] = useState("transport");
  const [text, setText] = useState("");
  const result = expenseSum(text);
  return <details>
    <summary>合计多笔费用</summary>
    <label>合计分类 <select value={category} onChange={event => setCategory(event.target.value)}>
      {Object.entries(categories).filter(([key]) => key !== "meal")
        .map(([key, name]) => <option key={key} value={key}>{name}</option>)}
    </select></label>
    <Input.TextArea aria-label="每行一笔金额" rows={3} value={text}
      placeholder="每行一笔金额，例如 12.50" onChange={event => setText(event.target.value)}/>
    <div role="status">{result.error ?? (result.amount !== undefined &&
      `${result.count} 笔共 ${result.amount.toFixed(2)} 元`)}</div>
    <div className="meta-line">替换当前分类的草稿。保存分项预算时只保留合计。</div>
    <Button disabled={busy || result.amount === undefined} onClick={() => {
      if (result.amount !== undefined) onApply(category, result.amount);
    }}>替换{categories[category]}金额</Button>
  </details>;
}
