import { useState } from "react";
import type { ActualExpense } from "../types";
import { budgetSplit, weightedCents } from "../selectors/budgetSplit";
import { ExpenseSettlement } from "./ExpenseSettlement";

/** 试算只改变本地勾选状态。账本保存后由父组件按版本重建，避免删除后序号错位。 */
export function ExpenseSplit({ entries, travelers }: { entries: ActualExpense[]; travelers?: number }) {
  const [count, setCount] = useState(Math.min(20, Math.max(2, travelers ?? 2)));
  const [weighted, setWeighted] = useState(false);
  const [weights, setWeights] = useState<string[]>([]);
  const [excluded, setExcluded] = useState(new Set<number>());
  const cents = entries.reduce((total, item, index) => total + (excluded.has(index) ? 0 : item.cents), 0);
  // 新增参与人默认一份。只保留当前人数对应的输入，避免重新增加人数时沿用已移除者的份额。
  const shares = Array.from({length:count}, (_, index) => weights[index] ?? "1");
  const amounts = weightedCents(cents, weighted ? shares : shares.map(() => "1"));
  return <details>
    <summary>分摊实付</summary>
    <div className="meta-line">只勾选共同支出。均摊余分按人员编号从小到大补齐。</div>
    <label>分摊人数 <select value={count} onChange={event => {
      const next = Number(event.target.value);
      setWeights(shares.slice(0, next));
      setCount(next);
    }}>
      {Array.from({length:19}, (_, index) => <option key={index} value={index + 2}>{index + 2} 人</option>)}
    </select></label>
    <div style={{maxHeight:200,overflowY:"auto"}}>
      {entries.map((item, index) => <div key={index}><label>
        <input type="checkbox" checked={!excluded.has(index)} onChange={event => {
          const next = new Set(excluded);
          if (event.target.checked) next.delete(index);
          else next.add(index);
          setExcluded(next);
        }}/> #{index + 1} · {item.spent_on || "未填日期"} · {item.label} · {(item.cents / 100).toFixed(2)} 元
      </label></div>)}
    </div>
    <label><input type="checkbox" checked={weighted} onChange={event => setWeighted(event.target.checked)}/>按份额分摊</label>
    {weighted && cents > 0 ? <div>
      <div>共 {(cents / 100).toFixed(2)} 元，按余数从大到小补分。</div>
      {shares.map((value, index) => <div key={index}><label>第 {index + 1} 人
        <input aria-label={`第 ${index + 1} 人份额`} style={{width:54}} inputMode="numeric" maxLength={3}
          value={value} onChange={event => setWeights(shares.map((share, position) =>
            index === position ? event.target.value : share))}/> 份
      </label>{amounts && ` · ${(amounts[index] / 100).toFixed(2)} 元`}</div>)}
      {!amounts && <div role="alert">请填写 1 至 999 的整数份额。</div>}
    </div> : <div role="status">{cents > 0
      ? `共 ${(cents / 100).toFixed(2)} 元，${budgetSplit(cents, count)}`
      : "请勾选需要分摊的支出。"}</div>}
    {/* 份额输入中途可能为空。保留结算组件和展开状态，人数变化时才重建。 */}
    <ExpenseSettlement key={count} due={cents > 0 ? amounts : null} entries={entries} excluded={excluded}/>
  </details>;
}
