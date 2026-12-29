import { Button, Input, InputNumber, Space } from "antd";
import { useState } from "react";
import type { MealBudgetLine } from "../types";

type Restaurant = Omit<MealBudgetLine,"diners"|"per_person"> & {per_person:number|null};

// 与服务端分项预算的餐次上限一致，查询添加和复制都不能生成无法保存的草稿。
const maxMeals = 100;

// 每一行代表一次用餐；允许同一家店选两次，也可单独移除。
export function MealBudget({lines,onChange,travelers}:{lines:MealBudgetLine[];onChange:(lines:MealBudgetLine[])=>void;travelers:number}) {
  const [query,setQuery]=useState("");
  const [diners,setDiners]=useState<number|null>(travelers);
  const [hits,setHits]=useState<Restaurant[]>([]);
  const [busy,setBusy]=useState(false);
  const [message,setMessage]=useState("");
  // 按餐次索引修改就餐人数，同一门店被选作两餐时仍可分别调整。
  // 保留选店时的人均参考价，人数变化不触发查询，提交仍由预算编辑器统一处理。
  function changeDiners(index: number, delta: number) {
    onChange(lines.map((line, i) => i === index
      ? { ...line, diners: Math.max(1, Math.min(100, line.diners + delta)) }
      : line));
  }
  async function search() {
    setBusy(true);setMessage("");setHits([]);
    try {
      const reply=await fetch("/api/map/restaurants?q="+encodeURIComponent(query.trim()));
      if (!reply.ok) throw new Error("高德餐饮查询暂不可用");
      const matches:Restaurant[]=await reply.json();
      setHits(matches);
      if (!matches.length) setMessage("未找到餐馆，请补充城市或门店名称。");
    } catch(e) {setMessage((e as Error).message);}
    finally {setBusy(false);}
  }
  return <details><summary>按餐馆估算餐费</summary>
    <p>选择各餐门店和人数，保存后用逐餐合计替换餐饮预算。参考价可能与实际账单不同。</p>
    <Space.Compact block><Input aria-label="餐馆名称" placeholder="城市和餐馆名称" disabled={busy} value={query}
      onChange={e=>{setQuery(e.target.value);setHits([]);setMessage("");}}/>
      <Button loading={busy} disabled={!query.trim()} onClick={search}>查人均价</Button></Space.Compact>
    <label>本餐人数 <InputNumber aria-label="本餐人数" min={1} max={100} precision={0} value={diners} onChange={setDiners}/></label>
    <div role="status">{message}</div>
    {hits.map(hit=><p key={hit.poi_id}>{hit.name} · {hit.address}<br/>
      {hit.per_person===null ? "暂无人均价" : <>高德参考 ¥{hit.per_person}/人　<Button size="small" disabled={!diners || lines.length >= maxMeals}
        onClick={()=>{if(diners && hit.per_person!==null) onChange([...lines,{...hit,per_person:hit.per_person,diners}]);}}>加入一餐</Button></>}
    </p>)}
    {lines.length >= maxMeals && <p role="status">已达 100 餐上限，请先移除一餐。</p>}
    {lines.map((line,i)=><p key={line.poi_id+"-"+i}>{line.name} · {line.per_person} 元 × {line.diners} 人 = {Number((line.per_person*line.diners).toFixed(2))} 元　
      <Button size="small" aria-label={`减少第${i+1}餐人数`} disabled={line.diners <= 1}
        onClick={() => changeDiners(i, -1)}>减一人</Button>
      <Button size="small" aria-label={`增加第${i+1}餐人数`} disabled={line.diners >= 100}
        onClick={() => changeDiners(i, 1)}>加一人</Button>
      {/* 沿用这餐已确认的参考价和人数，追加至末尾，避免重排已有餐次。 */}
      <Button size="small" aria-label={`复制第${i+1}餐`} disabled={lines.length >= maxMeals}
        onClick={() => onChange([...lines, { ...line }])}>再吃一餐</Button>
      {/* 同一家店可能重复出现，读屏时按餐次区分移除目标。 */}
      <Button size="small" aria-label={`移除第${i+1}餐`}
        onClick={()=>onChange(lines.filter((_,index)=>index!==i))}>移除</Button></p>)}
  </details>;
}
