import { useState } from "react";
import { Button, Popconfirm } from "antd";
import { useLocalPairs } from "../hooks/useLocalPairs";
import { localTime, minuteOfDay, visitSummary } from "../selectors/visits";
import { downloadText } from "../downloadText";

type Activity={id:string;label:string;text:string};
type Store=ReturnType<typeof useLocalPairs>;

/** 用活动指纹关联起止时刻。计时中保存日期，避免次日误把同一钟点当作当天。 */
function VisitEditor({store,id,date}:{store:Store;id:string;date?:string}) {
  const [from="",to=""]=(store.values.get(id)||"").split("~");
  const timer=store.values.get(`timer:${id}`);
  const expected=store.values.get(`expected:${id}`);
  const [start,setStart]=useState(from);
  const [end,setEnd]=useState(to);
  const [target,setTarget]=useState(expected||"");
  const [error,warn]=useState("");
  const actual=minuteOfDay(to)-minuteOfDay(from);
  const delta=actual-Number(expected);
  function tick() {
    const now=localTime(new Date());
    if ((date && date!==now.day) || (timer && !timer.startsWith(now.day))) return warn("日期不符，请取消计时后按行程日补记。");
    if (!timer) {
      store.change(`timer:${id}`,`${now.day} ${now.time}`);
    } else {
      const first=timer.slice(-5);
      if (now.time<=first) return warn("按分钟记录，请在下一分钟或之后结束。");
      store.changeMany([[id,`${first}~${now.time}`],[`timer:${id}`,""]]);
      setStart(first);setEnd(now.time);
    }
    warn("");
  }
  return <>
    <small>按设备当地时间计时，跨日请分开补记。保存只更新本机记录。</small>
    {timer && <p>从 {timer} 开始</p>}
    {!from && <Button onClick={tick}>{timer?"结束计时":"开始计时"}</Button>}
    {timer && <Button onClick={()=>{store.change(`timer:${id}`,"");warn("")}}>取消计时</Button>}
    {error && <p role="alert">{error}</p>}
    {!timer && <div>
      <label>实际开始<input type="time" value={start} onChange={event=>setStart(event.target.value)}/></label>
      <label>实际结束<input type="time" value={end} onChange={event=>setEnd(event.target.value)}/></label>
      <Button disabled={!(minuteOfDay(end)>minuteOfDay(start))} onClick={()=>{store.change(id,`${start}~${end}`);warn("")}}>保存实游</Button>
      {start && end && end<=start && <small>结束时间须晚于同日开始时间</small>}
      {from && <Popconfirm title="清除此活动的起止时间？" onConfirm={()=>{store.change(id,"");setStart("");setEnd("")}}>
        <Button>清除实游</Button>
      </Popconfirm>}
    </div>}
    <label>预计分钟<input inputMode="numeric" value={target} onChange={event=>setTarget(event.target.value)}/></label>
    <Button disabled={!!target && (!/^[1-9]\d{0,3}$/.test(target)||+target>1440)} onClick={()=>store.change(`expected:${id}`,target)}>保存预期</Button>
    {actual>0 && <output>实际 {actual} 分钟{expected && `，预期 ${expected} 分钟，${delta===0?"正好":`${delta>0?"超出":"节省"} ${Math.abs(delta)} 分钟`}`}</output>}
  </>;
}

/** 完成、跳过与实游时间分开记录。当前日程删改的活动不再计入本日汇总或下载。 */
export function VisitLog({storage,date,activities}:{storage:string;date?:string;activities:Activity[]}) {
  const store=useLocalPairs(`visit:${storage}`);
  const [active,select]=useState("");
  const current=activities.find(item=>item.id===active)??activities[0];
  const records=activities.flatMap(item=>{
    const span=store.values.get(item.id);
    return span?[{...item,span}]:[];
  });
  const summary=visitSummary(records.map(item=>item.span));
  function save() {
    const lines=records.map(item=>`${item.label} ${item.span.replace("~","–")} ${item.text}`);
    downloadText("实游记录.txt",[date||"当日",...lines,summary].join("\n"));
  }
  return <details className="visit-log">
    <summary>实游时间</summary>
    <select aria-label="选择实游活动" value={current.id} onChange={event=>select(event.target.value)}>
      {activities.map(item=><option key={item.id} value={item.id}>{item.label} · {item.text}{store.values.has(`timer:${item.id}`)?"（计时中）":""}</option>)}
    </select>
    <VisitEditor key={current.id} store={store} id={current.id} date={date}/>
    {store.failed && <p>本机保存失败，离开后记录可能丢失</p>}
    <p>{summary}</p>
    <Button disabled={!records.length} onClick={save}>下载实游记录</Button>
  </details>;
}
