import { useState } from "react";
import type { Reservation } from "../types";
import { departureEstimate } from "../selectors/reservationTiming";

/** 以订单入住日为第零天，晚数按日历累加。仅核对日期，不猜测酒店规定的退房时刻。 */
export function HotelStay({arrival,end,bookings=[]}:{arrival:string; end?:string; bookings?:Reservation[]}) {
  const [nights,setNights] = useState("");
  const [leave,setLeave] = useState("");
  // 不同车站的路程可能不同，每张票独立填写，空白表示没有计入车程。
  const [roads,setRoads] = useState<Record<string,string>>({});
  const checkout = new Date(arrival+"T00:00:00Z");
  const valid = /^[1-9]\d{0,2}$/.test(nights) && Number(nights)<=365 && Number.isFinite(checkout.getTime());
  if (valid) checkout.setUTCDate(checkout.getUTCDate()+Number(nights));
  const date = valid ? checkout.toISOString().slice(0,10) : "";
  // 对照退房当天的车票与航班，建议到达时间已经扣除进站或登机预留时间。
  const tickets = bookings.filter(item=>item.date===date && (item.kind==="flight" || item.kind==="train"));
  return <details>
    <summary>核对退房日期</summary>
    <label>住宿晚数 <input inputMode="numeric" size={5} value={nights} onChange={event=>setNights(event.target.value)}/></label>
    <div role="status">{date ? `预计退房 ${date}${end && date>end ? "，晚于行程结束日，请核对续住安排。" : ""}`
      : nights ? "请填写 1 至 365 晚。" : "按入住日试算，不修改订单。"}</div>
    {!!tickets.length && <div>
      <label>预计离店时刻 <input type="time" value={leave} onChange={event=>setLeave(event.target.value)}/></label>
      {leave && tickets.map((ticket,index)=>{
        const target = departureEstimate(ticket,0)?.arrive;
        if (!target) return null;
        const key = JSON.stringify([date,ticket.name,ticket.deadline,index]);
        const road = roads[key] ?? "";
        const invalid = road !== "" && !/^\d{1,4}$/.test(road);
        const gap = (Date.parse(target.replace(" ","T")+"Z")-Date.parse(`${date}T${leave}Z`))/60000 - Number(road);
        return <div key={key}>
          <label>{ticket.name} · 离店路程分钟 <input size={5} inputMode="numeric" value={road} aria-invalid={invalid}
            onChange={event=>setRoads({...roads,[key]:event.target.value})}/></label>
          {invalid ? <div role="alert">路程请填 0 至 9999 的整数分钟。</div> :
            <div role="status">距建议到达时间{gap<0 ? `晚了 ${-gap} 分钟` : `还剩 ${gap} 分钟`}，{road ? `已扣路程 ${Number(road)} 分钟` : "未扣路程"}。</div>}
        </div>;
      })}
    </div>}
  </details>;
}
