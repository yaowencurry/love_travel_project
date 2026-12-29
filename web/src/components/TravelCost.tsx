import { useState } from "react";
import { Button, Checkbox, Input } from "antd";
import { cashCount, discounted, fuelCost, notes, passCost, unitPrice } from "../selectors/travelCost";
import type { CostDraft, Estimate } from "../selectors/travelCost";

type Tool = {
  title:string;
  hint:string;
  fields:[string,string][];
  calculate:(draft:CostDraft)=>Estimate;
  transferable?:boolean;
};

/** 同一个折叠入口一次只展示一项试算，各工具独立保存本次抽屉内的输入。 */
const tools:Tool[] = [
  {title:"折扣与抵扣",hint:"比如八五折填 8.5，先打折再扣券，抵扣可留空。",calculate:discounted,transferable:true,
    fields:[["original","原价（元）"],["rate","打几折"],["coupon","折后抵扣（元）"]]},
  {title:"比包装单价",hint:"比较特产或补给，甲乙数量请使用相同单位，如克或瓶。",calculate:unitPrice,
    fields:[["left","甲总价（元）"],["units","甲数量"],["right","乙总价（元）"],["other","乙数量"]]},
  {title:"自驾油费",hint:"按单程里程和平均油耗估算，不含路桥及停车费。",calculate:fuelCost,transferable:true,
    fields:[["distance","里程（公里）"],["litres","百公里油耗（升）"],["price","每升油价（元）"]]},
  {title:"清点人民币",hint:"按面额填写纸币和硬币数量，空白按零计。",calculate:cashCount,
    fields:notes.map(value=>[String(value),`${value>=100?`${value/100}元`:`${value/10}角`}数量`])},
  {title:"景点套票比价",hint:"只填套票有效期内能覆盖、且你确实计划去的景点。按同一人数比较。",calculate:passCost,
    fields:[["pass","套票价格（元）"],["tickets","单买票价（每行一项）"]]},
];

export function TravelCost({occupied,apply}:{occupied:boolean;apply:(amount:string)=>void}) {
  const [index,setIndex] = useState(0);
  const [drafts,setDrafts] = useState<Record<number,CostDraft>>({});
  const tool = tools[index];
  const draft = drafts[index] ?? {};
  const estimate = tool.calculate(draft);
  function change(key:string,value:string) {
    setDrafts({...drafts,[index]:{...draft,[key]:value}});
  }
  return <details className="cost-helper">
    <summary>旅途算价</summary>
    <select aria-label="试算项目" value={index} onChange={event=>setIndex(Number(event.target.value))}>
      {tools.map((item,position)=><option key={item.title} value={position}>{item.title}</option>)}
    </select>
    <p className="meta-line">{tool.hint}</p>
    <div className="cost-fields">
      {tool.fields.map(([key,label])=><label key={key}>{label}
        {key==="tickets" ? <Input.TextArea aria-label={label} rows={4} maxLength={2000} value={draft[key] ?? ""}
          onChange={event=>change(key,event.target.value)}/> :
          <Input aria-label={label} inputMode={tool.calculate===cashCount?"numeric":"decimal"} value={draft[key] ?? ""}
            onChange={event=>change(key,event.target.value)}/>}
      </label>)}
    </div>
    {tool.calculate===fuelCost && <Checkbox checked={!!draft.roundTrip}
      onChange={event=>change("roundTrip",event.target.checked?"yes":"")}>原路往返</Checkbox>}
    <div aria-live="polite">{estimate.valid ? <output>{estimate.message}</output> : <small>{estimate.message}</small>}</div>
    {/* 清点与比价不代表实际支付。其余试算也必须经用户确认，且不覆盖现有草稿。 */}
    {tool.transferable && <Button size="small" disabled={occupied || !estimate.amount}
      onClick={()=>{if (!occupied && estimate.amount) apply(estimate.amount);}}>填入空白实付</Button>}
    <Button type="link" size="small" onClick={()=>setDrafts({...drafts,[index]:{}})}>清空试算</Button>
  </details>;
}
