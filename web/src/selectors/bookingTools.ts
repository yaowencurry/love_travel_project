import type { Reservation } from "../types";
import { bookingKinds, chronologicalBookings, departureEstimate } from "./reservationTiming";
import { ledgerAmount } from "./ledgerView";

export const allBookings = {keyword:"",kind:"",date:""};
export type BookingFilter = typeof allBookings;

/** 以票面信息关联本机记录。改签或更换地点后不沿用旧票的核对状态。 */
export function bookingRows(bookings:Reservation[]) {
  return chronologicalBookings(bookings).map(({booking,index})=>({
    booking,index,
    id:JSON.stringify([booking.kind,booking.date,booking.deadline,booking.name,booking.place]),
    label:`${booking.date} ${booking.deadline.slice(0,5)} · ${booking.name}`,
  }));
}
export type Rows = ReturnType<typeof bookingRows>;

export function bookingMatches(booking:Reservation,filter:BookingFilter) {
  const normalize = (value:string)=>value.normalize("NFKC").trim().toLowerCase();
  return (!filter.kind || booking.kind===filter.kind) && (!filter.date || booking.date===filter.date) &&
    normalize(`${booking.name} ${booking.place.name}`).includes(normalize(filter.keyword));
}

/** 只对有明确取消时刻的记录倒计时，未填不推断为不可取消。先列仍有效的最近期限。 */
export function cancellationRows(rows:Rows,now:number) {
  return rows.flatMap(({booking,id})=>{
    if (!booking.cancel_by) return [];
    const deadline = Date.parse(`${booking.cancel_by.slice(0,16)}:00+08:00`);
    if (!Number.isFinite(deadline)) return [];
    const minutes = Math.ceil((deadline-now)/60000);
    return [{id,deadline,name:booking.name,time:booking.cancel_by.slice(0,16).replace("T"," "),
      expired:deadline<=now,message:minutes<=0?"已过截止时间":`还剩 ${minutes} 分钟`}];
  }).sort((left,right)=>Number(left.expired)-Number(right.expired) || left.deadline-right.deadline);
}

/** 空白整笔跳过，已填一半和超付均拒绝合计，不把未知的已付金额当作零。 */
export function balances(rows:Rows,values:Map<string,string>) {
  const lines = rows.map(({id})=>{
    const total = values.get(`total/${id}`)?.trim() ?? "";
    const paid = values.get(`paid/${id}`)?.trim() ?? "";
    if (!total && !paid) return null;
    const rest = ledgerAmount(total)-ledgerAmount(paid);
    return Number.isFinite(rest) && rest>=0 ? rest : NaN;
  });
  const filled = lines.filter((value):value is number=>value!==null);
  return {lines,filled:filled.length,cents:filled.reduce((sum,value)=>sum+value,0)};
}

/** 只导出勾选项的时间、名称与地名，不序列化本机凭证、座位、支付数据及坐标。 */
export function bookingBrief(rows:Rows) {
  return rows.map(({booking})=>[
    `${bookingKinds[booking.kind].name} · ${booking.name}`,
    `${booking.date} ${booking.deadline.slice(0,5)} ${bookingKinds[booking.kind].timing}`,
    `建议抵达 ${departureEstimate(booking,0)?.arrive ?? "请核对票面时间"}`,
    booking.place.name,
  ].join("\n")).join("\n\n");
}
