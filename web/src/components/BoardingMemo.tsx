import { useState } from "react";
import { Button, Input } from "antd";
import type { Reservation } from "../types";
import { timeBeforeBooking } from "../selectors/reservationTiming";

/** 预订按北京时间录入。由浏览器在出发日期应用目标地区夏令时规则，不套用今天的时差。 */
function DepartureZone({booking}:{booking:Reservation}) {
  const [zone,setZone] = useState("");
  const instant = new Date(`${booking.date}T${booking.deadline.slice(0,5)}:00+08:00`);
  if (!Number.isFinite(instant.getTime())) return null;
  const local = zone && new Intl.DateTimeFormat("sv-SE",{timeZone:zone,year:"numeric",month:"2-digit",day:"2-digit",
    hour:"2-digit",minute:"2-digit",hourCycle:"h23"}).format(instant);
  // 两边都使用日历日期，避免设备时区影响跨日判断。
  const date = local.slice(0,10);
  const relative = date < booking.date ? "前一天" : date > booking.date ? "后一天" : "同一天";
  return <div><label>对照时区 <select value={zone} onChange={event=>setZone(event.target.value)}>
    <option value="">按北京时间出发</option>
    {Object.entries({"Asia/Tokyo":"东京","Asia/Bangkok":"曼谷","Europe/London":"伦敦","Europe/Paris":"巴黎",
      "America/New_York":"纽约","America/Los_Angeles":"洛杉矶","Pacific/Honolulu":"檀香山","UTC":"UTC"}).map(([id,name])=>
      <option key={id} value={id}>{name}</option>)}
  </select></label>{local && <div role="status">北京时间 {booking.deadline.slice(0,5)} 对应当地 {local}（{relative}）</div>}</div>;
}

/** 检票口随时可能改变，限定在当前标签页。改签时换键，不沿用旧票的信息。 */
export function boardingKey(plan: string, booking: Reservation) {
  return "travel:boarding:" + JSON.stringify([plan, booking.kind, booking.name, booking.date,
    booking.deadline, booking.place.name]);
}

export function BoardingMemo({storage, booking}: {storage: string; booking: Reservation}) {
  const flight = booking.kind === "flight";
  // 不同航司开放值机的时间不同。按用户提供的提前小时数倒推，不推断航司政策。
  const [hours, setHours] = useState("");
  const checkIn = /^[1-9]\d{0,2}$/.test(hours) && Number(hours) <= 720
    ? timeBeforeBooking(booking, Number(hours)*60).slice(0,16).replace("T"," ") : "";
  const [memo, setMemo] = useState(() => {
    try {
      const value: unknown = JSON.parse(sessionStorage.getItem(storage) ?? "null");
      if (Array.isArray(value) && value.length === 2 && value.every(item => typeof item === "string")) {
        return {gate:String(value[0]), seat:String(value[1])};
      }
    } catch {
      // 本机无法读取时允许重新填写，写入失败时保留草稿。
    }
    return {gate:"", seat:""};
  });
  const [draft, setDraft] = useState(memo);
  const [failed, setFailed] = useState(false);
  const gate = flight ? "登机口" : "检票口";
  const seat = flight ? "座位号" : "车厢和座位";
  // 两项一起更新，避免保存过程中只写入一半。清空时同时清除已保存和草稿。
  function save(next: typeof memo) {
    try {
      if (next.gate || next.seat) sessionStorage.setItem(storage, JSON.stringify([next.gate, next.seat]));
      else sessionStorage.removeItem(storage);
      setMemo(next);
      setDraft(next);
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }
  return <details>
    <summary style={{overflowWrap:"anywhere"}}>{flight ? "登机" : "乘车"}备忘
      {memo.gate && ` · ${gate} ${memo.gate}`}{memo.seat && ` · ${memo.seat}`}</summary>
    <div className="meta-line">仅存当前标签页，不会自动更新，请核对现场屏幕。</div>
    <DepartureZone booking={booking}/>
    {flight && <div>
      <label>起飞前 <input aria-label="提前值机小时" size={5} inputMode="numeric"
        value={hours} onChange={event => setHours(event.target.value)}/> 小时开放值机</label>
      <div className="meta-line">按航司通知试算，不保存、不自动值机。</div>
      {hours && <div role="status">{checkIn ? `预计开放 ${checkIn}（北京时间）` : "请填 1 至 720 的整数。"}</div>}
    </div>}
    <label>{gate}<Input maxLength={16} value={draft.gate}
      onChange={event => setDraft({...draft,gate:event.target.value})}/></label>
    <label>{seat}<Input maxLength={32} value={draft.seat}
      onChange={event => setDraft({...draft,seat:event.target.value})}/></label>
    <Button size="small" disabled={draft.gate.trim() === memo.gate && draft.seat.trim() === memo.seat}
      onClick={() => save({gate:draft.gate.trim(), seat:draft.seat.trim()})}>保存备忘</Button>
    {/* 恢复本标签页最后一次保存的两个字段，不删除已保存的票面信息。 */}
    {(draft.gate !== memo.gate || draft.seat !== memo.seat) &&
      <Button size="small" type="link" onClick={()=>{setDraft(memo);setFailed(false);}}>撤销备忘修改</Button>}
    {(memo.gate || memo.seat) && <Button type="link" size="small"
      onClick={() => save({gate:"", seat:""})}>清除备忘</Button>}
    {failed && <div role="alert">本次更改未保存，请检查浏览器存储权限。</div>}
  </details>;
}
