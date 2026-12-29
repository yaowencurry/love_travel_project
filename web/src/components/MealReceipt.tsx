import { useState } from "react";
import { Button } from "antd";
import type { MealBudgetLine } from "../types";

/** 同一餐厅可能计划多次用餐。按保存的餐次分别对照，只允许填入店名，实付金额始终由用户确认。 */
export function MealReceipt({lines, cents, occupied, fill}: {
  lines: MealBudgetLine[]; cents: number | null; occupied: boolean; fill: (name: string) => void;
}) {
  const [choice, setChoice] = useState("");
  const line = choice ? lines[Number(choice)] : undefined;
  const difference = line && cents !== null ? cents - Math.round(line.per_person * line.diners * 100) : null;
  return <div>
    <label>对照计划用餐 <select style={{width:"100%"}} value={choice} onChange={event => setChoice(event.target.value)}>
      <option value="">不对照</option>
      {lines.map((meal, index) => <option key={index} value={index}>
        第 {index + 1} 餐 · {meal.name} · {meal.diners} 人 · {(Math.round(meal.per_person * meal.diners * 100) / 100).toFixed(2)} 元
      </option>)}
    </select></label>
    {line && <>
      <Button type="link" size="small" disabled={occupied || line.name.length > 80}
        onClick={() => fill(line.name)}>填入餐厅名</Button>
      <div role="status">{difference === null ? "输入本餐实付金额即可核对。"
        : difference === 0 ? "与本餐预算一致。"
        : `${difference > 0 ? "超过本餐预算" : "比本餐预算少"} ${(Math.abs(difference) / 100).toFixed(2)} 元`}</div>
    </>}
  </div>;
}
