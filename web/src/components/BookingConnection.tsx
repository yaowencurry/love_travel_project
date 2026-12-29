import { useState } from "react";
import { Input } from "antd";
import type { Reservation } from "../types";
import { chronologicalBookings, connectionMargin } from "../selectors/reservationTiming";

/** 仅比较相邻两项，用户自行填写车程或参观时间，不将发车时刻当作到站时刻。 */
export function BookingConnection({ bookings }: { bookings: Reservation[] }) {
  const sorted = chronologicalBookings(bookings);
  const [position, setPosition] = useState(0);
  // 保存输入原文，失焦时不把负数、超限或小数自动改成另一个有效时长。
  // 同一版预订顺序固定，按组合隔离试算。来回切换不丢输入，也不套用上一段车程。
  const [drafts,setDrafts] = useState<Record<number,{duration:string;travel:string}>>({});
  const {duration,travel} = drafts[position] ?? {duration:"",travel:""};
  if (sorted.length < 2) return null;
  const first = sorted[position].booking;
  const second = sorted[position + 1].booking;
  const invalid = (value:string) => !!value && (!/^\d+$/.test(value) || Number(value)>10080);
  const margin = invalid(duration) || invalid(travel) ? null :
    connectionMargin(first, second, duration ? Number(duration) : null, travel ? Number(travel) : null);
  return <details>
    <summary>试算预订衔接</summary>
    <select aria-label="相邻预订" value={position} style={{maxWidth:"100%"}} onChange={event => {
      setPosition(Number(event.target.value));
    }}>
      {sorted.slice(1).map(({booking}, index) => <option key={index} value={index}>
        {sorted[index].booking.date.slice(5)} {sorted[index].booking.deadline.slice(0,5)} {sorted[index].booking.name} → {booking.date.slice(5)} {booking.deadline.slice(0,5)} {booking.name}
      </option>)}
    </select>
    <p className="meta-line">从首项票面时间算起，含乘车或参观时间。酒店按最晚到店算，下一项已预留 {second.buffer_minutes} 分钟。</p>
    <div><label>首项耗时 <Input aria-label="首项耗时分钟" inputMode="numeric" style={{width:100}}
      aria-invalid={invalid(duration)} value={duration} onChange={event=>setDrafts({...drafts,[position]:{duration:event.target.value,travel}})}/> 分钟</label></div>
    <div><label>换乘路程 <Input aria-label="换乘路程分钟" inputMode="numeric" style={{width:100}}
      aria-invalid={invalid(travel)} value={travel} onChange={event=>setDrafts({...drafts,[position]:{duration,travel:event.target.value}})}/> 分钟</label></div>
    {(invalid(duration)||invalid(travel)) && <div role="alert">请填写 0 到 10080 之间的整数分钟。</div>}
    {margin !== null && <div role="status">{margin < 0 ? `比建议抵达晚 ${-margin} 分钟`
      : margin === 0 ? "刚好赶上建议抵达时间" : `还剩 ${margin} 分钟`}</div>}
  </details>;
}
