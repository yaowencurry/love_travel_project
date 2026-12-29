import { useState } from "react";
import { Button, Input } from "antd";
import type { Reservation } from "../types";
import { useLocalPairs } from "../hooks/useLocalPairs";
import { downloadText } from "../downloadText";
import { bookingKinds } from "../selectors/reservationTiming";
import { allBookings, balances, bookingBrief, bookingMatches, bookingRows, cancellationRows, type Rows, type BookingFilter } from "../selectors/bookingTools";
import { useCurrentMinute } from "./NextBooking";

type Saved = {rows:Rows;notes:ReturnType<typeof useLocalPairs>};

function Search({rows,filter,change}:{rows:Rows;filter:BookingFilter;change:(filter:BookingFilter)=>void}) {
  return <>
    <Input allowClear aria-label="预订关键词" placeholder="车次、预订名称或地点" value={filter.keyword}
      onChange={event=>change({...filter,keyword:event.target.value})}/>
    <select aria-label="预订类型" value={filter.kind} onChange={event=>change({...filter,kind:event.target.value})}>
      <option value="">所有预订类型</option>
      {Object.entries(bookingKinds).map(([key,item])=><option key={key} value={key}>{item.name}</option>)}
    </select>
    <select aria-label="预订日期" value={filter.date} onChange={event=>change({...filter,date:event.target.value})}>
      <option value="">所有预订日期</option>
      {[...new Set(rows.map(row=>row.booking.date))].map(date=><option key={date}>{date}</option>)}
    </select>
  </>;
}

function Review({rows,notes}:Saved) {
  const [pending,setPending] = useState(false);
  const done = rows.filter(row=>notes.values.has(row.id));
  return <>
    <p className="meta-line">对照原订单核对日期、时刻和地点。勾选只在本机保存，不代表已值机或检票。</p>
    <output>已核 {done.length} / {rows.length}</output>
    <label><input type="checkbox" checked={pending} onChange={event=>setPending(event.target.checked)}/>只看待核对</label>
    {rows.filter(row=>!pending || !notes.values.has(row.id)).map(({id,label,booking})=><div key={id}>
      <label><input type="checkbox" aria-label={`核过 ${booking.name}`} checked={notes.values.has(id)}
        onChange={event=>notes.change(id,event.target.checked?"yes":"")}/> {label} · {booking.place.name}</label>
    </div>)}
    {pending && done.length===rows.length && <small>全部已核对。</small>}
  </>;
}

function Deadlines({rows}:{rows:Rows}) {
  const deadlines = cancellationRows(rows,useCurrentMinute());
  return <>
    <p className="meta-line">北京时间，仅按已填期限计算。能否取消及费用请核对原订单。</p>
    {deadlines.map(item=><div key={item.id}>{item.name} · {item.time} · {item.message}</div>)}
    {deadlines.length<rows.length && <small>另有 {rows.length-deadlines.length} 笔无明确期限。</small>}
  </>;
}

function Payments({rows,notes}:Saved) {
  const {lines,filled,cents} = balances(rows,notes.values);
  return <>
    <p className="meta-line">单位为元，未付款请填 0。空白订单不计入，仅保存在此浏览器，不写入账本。</p>
    {rows.map(({id,label,booking},index)=><div key={id}>{label}
      {["total","paid"].map(key=>{
        const name = key==="total"?"订单金额":"已付";
        return <label key={key}> {name} <input size={8} aria-label={`${booking.name} ${name}`} inputMode="decimal"
          value={notes.values.get(`${key}/${id}`) ?? ""} onChange={event=>notes.change(`${key}/${id}`,event.target.value)}/></label>;
      })}
      {lines[index]!==null && (Number.isFinite(lines[index]) ? <small> 待付 {(lines[index]/100).toFixed(2)} 元</small> :
        <div role="alert">请填齐两项非负金额，最多两位小数，已付不能超过订单金额。</div>)}
    </div>)}
    {!!filled && Number.isFinite(cents) && <output>已填 {filled} 笔 · 待付 {(cents/100).toFixed(2)} 元 · 未填 {rows.length-filled} 笔</output>}
  </>;
}

function Share({rows}:{rows:Rows}) {
  const [selected,setSelected] = useState<string[]>([]);
  const content = bookingBrief(rows.filter(row=>selected.includes(row.id)));
  return <>
    <p className="meta-line">仅生成勾选项的北京时间和地点。请核对预订名称、地址后再转发。</p>
    {rows.map(({id,label,booking})=><div key={id}><label>
      <input type="checkbox" aria-label={`分享 ${booking.name}`} checked={selected.includes(id)}
        onChange={event=>setSelected(event.target.checked?[...selected,id]:selected.filter(key=>key!==id))}/> {label}
    </label></div>)}
    {content && <div style={{whiteSpace:"pre-wrap"}}>{content}</div>}
    <Button size="small" disabled={!content} onClick={()=>downloadText("同行预订.txt","北京时间\n"+content)}>下载选中预订</Button>
  </>;
}

/** 仅隐藏未命中的详情，保留备忘草稿。提醒、冲突和衔接一直按全量计算。 */
export function BookingTools({bookings,plan,children}:{bookings:Reservation[];plan:string;
  children:(row:Rows[number],hidden:boolean)=>React.ReactNode}) {
  const [filter,setFilter] = useState(allBookings);
  const [tool,setTool] = useState("查找预订");
  const checks = useLocalPairs(`travel:review:${plan}`);
  const payments = useLocalPairs(`travel:payments:${plan}`);
  const rows = bookingRows(bookings);
  const results = rows.filter(row=>bookingMatches(row.booking,filter));
  const active = Boolean(filter.kind || filter.date || filter.keyword);
  const panels = [
    {name:"查找预订",body:<Search rows={rows} filter={filter} change={setFilter}/>},
    {name:"行前核对",body:<Review rows={rows} notes={checks}/>},
    {name:"取消期限",body:<Deadlines rows={rows}/>},
    {name:"尾款试算",body:<Payments rows={rows} notes={payments}/>},
    {name:"分享预订",body:<Share rows={rows}/>},
  ];
  if (!rows.length) return null;
  return <>
    <details className="booking-tools">
      <summary>整理已订行程</summary>
      <select aria-label="预订工具" value={tool} onChange={event=>setTool(event.target.value)}>
        {panels.map(panel=><option key={panel.name}>{panel.name}</option>)}
      </select>
      {panels.find(panel=>panel.name===tool)?.body}
      {(checks.failed || payments.failed) && <div role="alert">本机预订记录存取失败，离开页面可能丢失更改。</div>}
      {active && <Button size="small" onClick={()=>setFilter(allBookings)}>显示全部预订</Button>}
    </details>
    {active && <div role="status">下方显示 {results.length} / {rows.length} 笔，提醒与其他工具仍使用全部预订。</div>}
    {rows.map(row=>children(row,!results.includes(row)))}
  </>;
}
