import { useEffect, useState } from "react";
import { Button, Input } from "antd";
import { mapNavigation } from "../selectors/mapNavigation";
import { expenseSum } from "../selectors/expenseSum";

/** 适用于免计一段时间后按固定时长收费，未满一段按整段计。费率不跨日推断，也不写入账本。 */
function ParkingFee() {
  const [duration,setDuration] = useState("");
  const [free,setFree] = useState("0");
  const [unit,setUnit] = useState("");
  const [price,setPrice] = useState("");
  const rate = expenseSum(price).amount;
  const valid = [duration,free,unit].every(value=>/^\d{1,4}$/.test(value)) && Number(unit)>0 && rate!==undefined;
  const blocks = Math.ceil(Math.max(0,Number(duration)-Number(free))/Number(unit));
  return <details>
    <summary>试算停车费</summary>
    <div className="meta-line">先扣免费时间，余下不足一段按整段计。仅适用固定费率，不含封顶及阶梯定价。</div>
    <div><label>停车总分钟 <input size={6} inputMode="numeric" value={duration} onChange={event=>setDuration(event.target.value)}/></label></div>
    <div><label>免计分钟 <input size={6} inputMode="numeric" value={free} onChange={event=>setFree(event.target.value)}/></label></div>
    <div><label>每段分钟 <input size={6} inputMode="numeric" value={unit} onChange={event=>setUnit(event.target.value)}/></label></div>
    <div><label>每段金额 <input size={6} inputMode="decimal" value={price} onChange={event=>setPrice(event.target.value)}/> 元</label></div>
    <div role="status">{valid ? `计费 ${blocks} 段，预计 ${(blocks*Math.round(rate*100)/100).toFixed(2)} 元` : "请核对计费分钟和单价。"}</div>
  </details>;
}

type Position = {lat:number; lon:number; accuracy:number};
type Spot = {note:string; point?:Position; until?:string};

/** 按设备当地时间显示，不在后台安排通知。重新打开标签页后以当前时间重新核对。 */
function ParkingDeadline({until}:{until:string}) {
  const [now,setNow] = useState(Date.now);
  useEffect(()=>{
    const timer = window.setInterval(()=>setNow(Date.now()),15000);
    return ()=>window.clearInterval(timer);
  },[]);
  const minutes = Math.ceil((Date.parse(until)-now)/60000);
  return <div role="status">停车至 {until.replace("T"," ")} · {minutes>0 ? `剩余约 ${minutes} 分钟` : "已到期"}</div>;
}

/** 每个行程只在当前标签页记一个车位。定位需用户点击，核对后再写入，传给地图的链接不带车位说明。 */
export function ParkingSpot({plan}: {plan:string}) {
  const key = `travel:parking:${plan}`;
  const [saved, setSaved] = useState<Spot | undefined>(() => {
    try {
      const value: unknown = JSON.parse(sessionStorage.getItem(key) ?? "null");
      if (!value || typeof value !== "object" || !("note" in value) || typeof value.note !== "string") return;
      const point = "point" in value ? value.point : null;
      const until = "until" in value && typeof value.until === "string" && Number.isFinite(Date.parse(value.until)) ? value.until : undefined;
      if (point && typeof point === "object" && "lat" in point && typeof point.lat === "number" && Math.abs(point.lat) <= 90
          && "lon" in point && typeof point.lon === "number" && Math.abs(point.lon) <= 180
          && "accuracy" in point && typeof point.accuracy === "number") {
        return {note:value.note,until,point:{lat:point.lat,lon:point.lon,accuracy:point.accuracy}};
      }
      if (value.note) return {note:value.note,until};
    } catch {
      return;
    }
  });
  const [note, setNote] = useState("");
  // 修改时复制一份草稿，直到写入成功才替换原车位，取消后仍可使用原位置找车。
  const [editing,setEditing] = useState(false);
  const [until,setUntil] = useState("");
  const [point, setPoint] = useState<Position>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  function locate() {
    // 新定位成功才替换坐标，超时或拒绝权限不丢掉已取得的可用位置。
    setError("");
    if (!navigator.geolocation) return setError("当前环境无法定位，可只记车位说明。");
    setBusy(true);
    navigator.geolocation.getCurrentPosition(({coords}) => {
      setPoint({lat:coords.latitude,lon:coords.longitude,accuracy:Math.ceil(coords.accuracy)});
      setBusy(false);
    }, () => {
      setBusy(false);
      setError(point ? "定位失败，已保留上次坐标，请核对位置。" : "定位未授权或超时，可只记车位说明。");
    }, {enableHighAccuracy:true, timeout:10000, maximumAge:0});
  }
  function store(value?: Spot) {
    try {
      if (value) sessionStorage.setItem(key, JSON.stringify(value));
      else sessionStorage.removeItem(key);
      setSaved(value);
      setEditing(false);
      setNote("");
      setUntil("");
      setPoint(undefined);
      setError("");
    } catch {
      setError("本机存储不可用，车位记录未更新。");
    }
  }
  return <details>
    <summary>停车位置</summary>
    <ParkingFee/>
    <p className="meta-line">仅当前标签页保存，关页后可能丢失。定位可选，打开步行链接时会把坐标交给高德。</p>
    {saved && !editing ? <>
      <div style={{overflowWrap:"anywhere"}}>{saved.note}</div>
      {saved.until && <ParkingDeadline until={saved.until}/>}
      {saved.point && <a href={mapNavigation({...saved.point,name:"停车位置",crs:"WGS84"},"walk")}
        target="_blank" rel="noreferrer">步行找车</a>}
      <Button type="link" onClick={()=>{
        setNote(saved.note);
        setUntil(saved.until ?? "");
        setPoint(saved.point);
        setEditing(true);
      }}>修改车位</Button>
      <Button type="link" onClick={() => store()}>清除车位</Button>
    </> : <>
      <Input placeholder="例如 B2 蓝区 17" aria-label="车位说明" value={note} maxLength={120} onChange={event => setNote(event.target.value)}/>
      <Button type="link" loading={busy} onClick={locate}>获取当前位置</Button>
      {point && <div>{point.lat.toFixed(5)}, {point.lon.toFixed(5)} · 精度约 {point.accuracy} 米
        <Button type="link" onClick={() => setPoint(undefined)}>不用定位</Button></div>}
      <div><label>停车截止时间（可选，设备当地时间）<input type="datetime-local" value={until} onChange={event=>setUntil(event.target.value)}/></label></div>
      <Button disabled={busy || (!point && !note.trim())} onClick={() => store({note:note.trim(), point, until})}>
        {editing ? "保存车位修改" : "记下车位"}</Button>
      {editing && <Button disabled={busy} onClick={()=>{
        setNote("");
        setPoint(undefined);
        setUntil("");
        setError("");
        setEditing(false);
      }}>取消修改车位</Button>}
    </>}
    {error && <div role="status">{error}</div>}
  </details>;
}
