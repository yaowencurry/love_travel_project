import { useState } from "react";

/** 空白表示尚未称重，若已称部分超限可以提前报警，物品全部称完才显示剩余额度。 */
export function PackingWeight({items}:{items:string[]}) {
  const [weights, setWeights] = useState(new Map<string,string>());
  const [limit, setLimit] = useState("");
  // 空箱独立计重，不改变清单件数。留空时沿用只称物品的试算。
  const [tare, setTare] = useState("");
  const invalid = (text = "") => !!text.trim() && !/^\d{1,7}$/.test(text.trim());
  const values = items.map(item => weights.get(item)?.trim() ?? "").filter(Boolean);
  const missing = items.length - values.length;
  const grams = values.reduce((sum, value) => sum + Number(value),Number(tare));
  const valid = !invalid(tare) && !values.some(invalid) && Number.isSafeInteger(grams);
  const max = /^\d{1,4}(\.\d{1,3})?$/.test(limit) ? Math.round(Number(limit)*1000) : 0;
  return <details>
    <summary>行李称重试算</summary>
    <div className="meta-line">填写每项总重（克），含未打包物品。空箱留空按零计，试算不保存。</div>
    <div><label>空箱重量（克）<input size={7} inputMode="numeric" value={tare}
      aria-invalid={invalid(tare)} onChange={event => setTare(event.target.value)}/></label>
      {invalid(tare) && " 请填写整数克数"}</div>
    <label>限重（千克）<input inputMode="decimal" size={7} value={limit}
      onChange={event => setLimit(event.target.value)}/></label>
    {items.map(item => <div key={item}><label>{item} <input size={7} inputMode="numeric"
      aria-label={`${item}重量`} aria-invalid={invalid(weights.get(item))} value={weights.get(item) ?? ""}
      onChange={event => setWeights(new Map(weights).set(item,event.target.value))}/> 克</label>
      {invalid(weights.get(item)) && " 请填写整数克数"}</div>)}
    <div role="status">{!valid ? "重量请填非负整数，最多七位。" : <>
      已称 {grams} 克{missing > 0 && `，${missing} 项未称重`}
      {limit && (!max ? "，请输入正数限重，最多三位小数" : grams > max
        ? `，超出 ${grams-max} 克` : !missing && `，剩余 ${max-grams} 克`)}
    </>}</div>
  </details>;
}
