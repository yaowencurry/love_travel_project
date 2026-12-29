import { useState } from "react";
import { Button, Input, Popconfirm } from "antd";
import { foreignAmount } from "../selectors/foreignAmount";

/** 按账单实际汇率辅助填入人民币，不查询实时价格，也不向服务端提交原币和汇率。 */
export function ExpenseExchange({apply, busy, price}: {apply: (price:string) => void; busy:boolean; price:string}) {
  const [amount, setAmount] = useState("");
  const [rate, setRate] = useState("");
  const [reverse, setReverse] = useState(false);
  const result = foreignAmount(amount, rate, reverse);
  return <details>
    <summary>外币折算</summary>
    <div className="meta-line">请按账单填写汇率。账本只保存折算后的人民币金额。</div>
    <label>外币金额<Input inputMode="decimal" disabled={busy} value={amount}
      placeholder="最多 3 位小数" onChange={event => setAmount(event.target.value)}/></label>
    <div><label><input type="checkbox" disabled={busy} checked={reverse} onChange={event=>{
      // 切换方向后原报价不再适用，避免误用相同数字导致记账错误。
      setReverse(event.target.checked);
      setRate("");
    }}/>按人民币报价</label></div>
    <label>{reverse ? "每元人民币折合外币" : "每单位外币折合人民币"}<Input inputMode="decimal" disabled={busy} value={rate}
      placeholder="最多 6 位小数" onChange={event => setRate(event.target.value)}/></label>
    <div role="status">{result ? `折合 ${result} 元` :
      amount && rate ? "请核对输入，折算后应在 0.01 元至 1 亿元之间。" : ""}</div>
    {/* 价格不同才拦截覆盖，空白表单沿用原来的一步填入。 */}
    {result && price.trim() && price.trim() !== result ?
      <Popconfirm title={`用 ${result} 元替换原金额 ${price} 元？`} okText="确认替换" cancelText="保留原金额"
        onConfirm={() => apply(result)}>
        <Button size="small" disabled={busy}>采用折算金额</Button>
      </Popconfirm> :
      <Button size="small" disabled={!result || busy} onClick={() => result && apply(result)}>采用折算金额</Button>}
  </details>;
}
