import { useRef, useState } from "react";
import { Button, Input } from "antd";
import type { AgentSession } from "../types";

/** 出示时只允许显示地点名称。原生模态框遮住备注，支持 Esc 退出，不调用定位或地图服务。 */
function DestinationCard({name}:{name:string}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [large,setLarge] = useState(false);
  return <>
    <Button size="small" type="link" onClick={()=>dialog.current?.showModal()}>向司机出示地点</Button>
    <dialog ref={dialog} aria-label="目的地出示卡" style={{width:"100vw",height:"100dvh",maxWidth:"100vw",maxHeight:"100dvh",boxSizing:"border-box",border:0,padding:24,background:"var(--canvas)",color:"var(--ink)"}}>
      <Button onClick={()=>dialog.current?.close()}>关闭出示卡</Button>
      <Button aria-pressed={large} onClick={()=>setLarge(!large)}>{large ? "还原字号" : "放大地名"}</Button>
      <p>您好，请送我到</p>
      <strong style={{fontSize:large ? "clamp(42px,12vw,80px)" : "clamp(28px,8vw,54px)",lineHeight:1.5,overflowWrap:"anywhere"}}>{name}</strong>
    </dialog>
  </>;
}

/** 先对总百分之一角秒取整，再拆分度分秒，进位时不会产生 60 秒。仅改变写法，保留原坐标系。 */
function dms(value:number, positive:string, negative:string) {
  const ticks = Math.round(Math.abs(value)*360000);
  const minutes = String(Math.floor(ticks/6000)%60).padStart(2,"0");
  const seconds = ((ticks%6000)/100).toFixed(2).padStart(5,"0");
  return `${Math.floor(ticks/360000)}°${minutes}′${seconds}″${value<0 ? negative : positive}`;
}

/** 以行程、坐标系、经纬度和名称区分地点，同一站跨日共用备注，互换时段后也能找回。 */
export function LocalPlaceNotes({session,onEdit}: {session: AgentSession; onEdit:(slot:string)=>void}) {
  // 备注按地点合并，反查时恢复同一地点对应的每个时段。检索词与备注只在浏览器内匹配。
  const slots = Object.entries(session.slot_places ?? {}).map(([slot,point]) => ({
    slot,point,key:`travel:note:${JSON.stringify([session.id, point.crs ?? "WGS84", point.lon, point.lat, point.name])}`
  }));
  const places = new Map(slots.map(({point,key})=>[key,point]));
  const [query,setQuery] = useState("");
  const [selection, select] = useState("");
  const [drafts, setDrafts] = useState<Record<string,string>>({});
  const [notes, setNotes] = useState(() => {
    try {
      return new Map(Array.from(places.keys(), key => [key, localStorage.getItem(key) ?? ""]));
    } catch {
      return null;
    }
  });
  const [failed, setFailed] = useState(false);
  // 仅保留最近一次成功删除的备注，撤销时核对地点且不得覆盖新的草稿。
  const [deleted,setDeleted] = useState<{key:string;text:string}>();
  const active = places.has(selection) ? selection : places.keys().next().value;
  if (!active) return null;
  if (!notes) return <div role="status">浏览器无法读取本机地点备注。</div>;
  const saved = notes.get(active) ?? "";
  const point = places.get(active);
  const value = drafts[active] ?? saved;
  const count = Array.from(places.keys()).filter(key => notes.get(key)).length;
  const normalized = (text:string)=>text.normalize("NFKC").toLowerCase().trim();
  const term = normalized(query);
  const matches = term ? slots.filter(({key})=>normalized(notes.get(key) ?? "").includes(term)) : [];
  return <details>
    <summary>本机地点备注 · {count} 处</summary>
    <div className="meta-line">仅在当前浏览器保存，不随行程导出。清空后保存可删除备注。</div>
    <select aria-label="选择备注地点" value={active} style={{width:"100%"}}
      onChange={event => {select(event.target.value); setFailed(false);}}>
      {/* 先显示草稿状态，尤其是改写已有备注或清空但尚未保存时。 */}
      {Array.from(places, ([key, point]) => {
        const original = notes.get(key) ?? "";
        const pending = (drafts[key] ?? original).trim() !== original;
        return <option key={key} value={key}>{pending ? "未保存 · " : original ? "已记 · " : ""}{point.name} · {point.lon},{point.lat}</option>;
      })}
    </select>
    {point && <DestinationCard name={point.name}/>}
    {point && <details>
      <summary>查看度分秒坐标</summary>
      <div className="meta-line">{point.crs ?? "WGS84"} · 先纬度后经度{point.crs === "GCJ02" && "，未转换，请勿作为 GPS 坐标导入。"}</div>
      <div style={{userSelect:"all"}}>{dms(point.lat,"N","S")} {dms(point.lon,"E","W")}</div>
    </details>}
    <Input.TextArea aria-label="地点备注内容" maxLength={500} placeholder="例如：北门左侧集合"
      value={value} onChange={event => setDrafts({...drafts, [active]:event.target.value})}/>
    {value !== saved && <Button size="small" onClick={()=>{
      setDrafts({...drafts,[active]:saved});
      setFailed(false);
    }}>放弃备注修改</Button>}
    <Button size="small" disabled={value.trim() === saved} onClick={() => persist(value.trim())}>保存本机备注</Button>
    {deleted?.key === active && !value && <Button size="small" onClick={()=>persist(deleted.text)}>撤销删除备注</Button>}
    {failed && <div role="alert">本机保存失败，请检查浏览器存储空间。</div>}
    {count>0 && <Input aria-label="按备注找活动" placeholder="按已保存的备注找活动"
      value={query} onChange={event=>setQuery(event.target.value)}/>}
    {term && count>0 && <section aria-label="备注对应时段" style={{overflowWrap:"anywhere"}}>
      {!matches.length && "没有匹配的备注"}
      {matches.map(({slot,key,point})=>{
        const [day,period] = slot.split("/");
        const label = period==="morning" ? "上午" : period==="afternoon" ? "下午" : "晚上";
        return <div key={slot}>{point.name} · {notes.get(key)}
          <Button type="link" size="small" onClick={()=>{select(key);setFailed(false);}}>查看此备注</Button>
          <Button type="link" size="small" onClick={()=>onEdit(slot)}>打开第 {day} 天{label}</Button>
        </div>;
      })}
    </section>}
  </details>;

  function persist(text:string) {
      if (!active || !notes) return;
      try {
        if (text) localStorage.setItem(active, text);
        else localStorage.removeItem(active);
        setDeleted(text ? undefined : {key:active,text:saved});
        // 最后一条删除后搜索框也会隐藏，不保留用户无法看到的筛选条件。
        if (!text && count === 1) setQuery("");
        setNotes(new Map(notes).set(active, text));
        setDrafts({...drafts, [active]:text});
        setFailed(false);
      } catch {
        setFailed(true);
      }
  }
}
