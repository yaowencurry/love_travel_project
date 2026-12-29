import { useEffect, useState } from "react";
import { Button, Input } from "antd";

/** 只试算账单明确列出的百分比，不预选费率。采用后仍须通过原账本按钮保存。 */
export function MealTip({cents, busy, apply}: {cents:number; busy:boolean; apply:(price:string) => void}) {
  const [rate, setRate] = useState("");
  const [applied, setApplied] = useState<{base:number; total:number}>();
  const included = applied?.total === cents;
  // 手动改价或采用外币折算后丢弃旧基数，即使稍后输入相同金额也按新餐价计算。
  useEffect(() => {
    if (applied && !included) setApplied(undefined);
  }, [applied, included]);
  const base = applied && included ? applied.base : cents;
  // 费率转成万分数再乘整数分，最多一亿元乘 10000 仍在安全整数范围内。
  const match = /^(\d{1,3})(?:\.(\d{1,2}))?$/.exec(rate.trim());
  const points = match ? Number(match[1]) * 100 + Number((match[2] ?? "").padEnd(2,"0")) : 0;
  const fee = Math.round(base * points / 10000);
  const total = base + fee;
  const valid = base > 0 && points > 0 && points <= 10000 && total <= 10000000000;
  const money = (value:number) => (value / 100).toFixed(2);
  return <details>
    <summary>计算小费或服务费</summary>
    <div className="meta-line">请先在实付金额填写未含费餐价。账单已含费用时无需再加。</div>
    <label>费率百分比<Input inputMode="decimal" disabled={busy} value={rate}
      placeholder="例如 12.5" onChange={event => setRate(event.target.value)}/></label>
    <div role="status">{valid ? `餐价 ${money(base)} 元，另加 ${money(fee)} 元，共 ${money(total)} 元`
      : rate ? "请核对餐价和费率（大于 0 至 100%，最多两位小数），合计不超过一亿元。" : ""}</div>
    <Button size="small" disabled={busy || !valid || total === cents} onClick={() => {
      // 再次调整费率时沿用未加费餐价，避免对已加的小费继续计费。
      setApplied({base, total});
      apply(money(total));
    }}>填入含费金额</Button>
    {included && <Button type="link" size="small" disabled={busy} onClick={() => {
      apply(money(base));
      setApplied(undefined);
    }}>恢复餐价</Button>}
  </details>;
}
