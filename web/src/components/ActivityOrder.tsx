import { useEffect, useState } from "react";
import { Alert, Button, Select, Space } from "antd";
import { ReservationCheck } from "./Reservations";
import { RouteComparison, type ActivityRow as Row } from "./RouteComparison";
import type { AgentSession } from "../types";
import { shorterDayRoutes } from "../selectors/mapNavigation";

const labels = {morning:"上午",afternoon:"下午",evening:"晚上"};
function label(key:string) {
  const [day,period]=key.split("/");
  return "第 "+day+" 天 · "+labels[period as keyof typeof labels];
}

export function ActivityOrder({session, save, busy}:{
  session:AgentSession;save:(fields:object)=>Promise<void>;busy:boolean;
}) {
  // 搜索展示日程正文；提交继续使用原时段键，同名活动也能按天区分。
  const periods = ["morning", "afternoon", "evening"] as const;
  const slots = (session.snapshots.at(-1)?.itinerary ?? []).flatMap(day =>
    periods.map(period => {
      const key = day.day + "/" + period;
      return { value: key, label: [label(key), day[period].trim()].filter(Boolean).join(" · ") };
    }));
  const [source,setSource]=useState(slots[0]?.value);
  const [target,setTarget]=useState<string>();
  // 预览和保存使用相同模式；切换模式时立即清空旧结果，避免提交过期的顺移预览。
  const [mode, setMode] = useState<"insert" | "swap">("insert");
  const [rows,setRows]=useState<Row[]>([]);const [error,setError]=useState("");
  const [departure,setDeparture]=useState<string>();const [attempt,setAttempt]=useState(0);
  // 调整选项时终止旧预览，确认操作沿用归档版本校验。
  useEffect(()=>{
    setRows([]);setError("");setDeparture(undefined);
    if(!target || target===source)return;
    const abort=new AbortController();
    fetch("/api/plans/"+session.id+"/activity-order",{method:"POST",signal:abort.signal,headers:{"Content-Type":"application/json"},body:JSON.stringify({source,target,mode})})
      .then(async r=>{if(!r.ok)throw Error("顺序预览失败，请重试。");return r.json();})
      .then((r:Row[])=>{if(!abort.signal.aborted)setRows(r);})
      .catch(e=>{if(!abort.signal.aborted)setError(e.message);});
    return ()=>abort.abort();
  },[session.id,source,target,mode,attempt]);
  const moved=rows.find(r=>r.key===target);
  const changed=rows.filter(r=>r.key!==r.original);
  // 顺移可能经过多个日期，固定预订不会跟着活动走。按变动后的全部时段去重取日号。
  const affectedDays = new Set(changed.map(row=>Number(row.key.split("/")[0])));
  const fixed = session.reservations?.filter(item=>affectedDays.has(item.day));
  const suggestions = shorterDayRoutes(session);
  return <Space direction="vertical" style={{width:"100%"}}>
    {suggestions.length > 0 && <details>
      <summary>查看减少折返的建议</summary>
      <p className="meta-line">保持上午不变，互换下午和晚上。只比较主地点直线距离，未计路况、追加地点和营业时间，请核对固定预订。</p>
      {suggestions.map(item => <div key={item.day}>
        第 {item.day} 天 · 直线少约 {item.km} 公里
        <div>{item.names}</div>
        <Button type="link" size="small" disabled={busy || (mode === "swap" && source === item.source && target === item.target)}
          onClick={() => {
            // 仅设置预览参数，不触发保存。统一经已有服务端调序预览核对活动内容。
            setRows([]);
            setMode("swap");
            setSource(item.source);
            setTarget(item.target);
          }}>预览互换</Button>
      </div>)}
    </details>}
    <label>要移动的活动</label><Select showSearch={{optionFilterProp:"label"}} aria-label="要移动的活动" style={{width:"100%"}} value={source} options={slots} onChange={v=>{setRows([]);setSource(v);setTarget(undefined);}}/>
    <label>移到哪个时段</label><Select showSearch={{optionFilterProp:"label"}} aria-label="移到哪个时段" style={{width:"100%"}} placeholder="选择目标时段" value={target}
      options={slots.filter(s=>s.value!==source)} onChange={v=>{setRows([]);setTarget(v);}}/>
    <label><input type="checkbox" checked={mode === "swap"} disabled={busy}
      onChange={event => {setRows([]); setMode(event.target.checked ? "swap" : "insert");}}/>
      只互换两个时段</label>
    {error && <Alert message={error} action={<Button onClick={()=>setAttempt(v=>v+1)}>重试</Button>}/>}
    {target && !rows.length && !error && <span role="status">正在预览顺序…</span>}
    {moved && <>
      <table className="order-diff"><caption>活动顺序对照</caption><thead><tr><th>活动</th><th>原时段</th><th>新时段</th></tr></thead>
        <tbody>{changed.map(r=><tr key={r.original}><td>{r.text}</td><td>{label(r.original)}</td><td>{label(r.key)}</td></tr>)}</tbody></table>
      {!!fixed?.length && <section aria-label="调序涉及日期的固定预订" className="meta-line">
        以下预订不会随活动移动，请核对时间。
        {fixed.map((item,index)=><div key={index}>第 {item.day} 天 · {item.deadline} · {item.name}</div>)}
      </section>}
      <RouteComparison rows={rows}/>
      <ReservationCheck key={moved.key+source} activityDay={Number(moved.key.split("/")[0])} bookings={session.reservations??[]}
        text={moved.text} place={moved.place??undefined} manual={departure??moved.departure??undefined} setManual={setDeparture}/>
      {departure === "" && moved.departure && <div role="status">调序后将清除原离开时间 {moved.departure}。</div>}
      <Button type="primary" loading={busy} onClick={()=>save({move:{source,target,mode,
        departure:departure || undefined, clear_departure:departure === "" || undefined}})}>确认调整顺序</Button>
    </>}
  </Space>;
}
