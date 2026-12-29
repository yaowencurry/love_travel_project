import { ledgerAmount } from "./ledgerView";

/** 等容量房型按最少房间均分人数，有余数时前几间各多一人。 */
export function allocateRooms(people:string,capacity:string) {
  if (![people,capacity].every(value=>/^[1-9]\d{0,2}$/.test(value))) return null;
  const guests = Number(people);
  const rooms = Math.ceil(guests/Number(capacity));
  return Array.from({length:rooms},(_,index)=>Math.floor(guests/rooms)+Number(index<guests%rooms));
}

/** 押金差额只供核对，不计算为实际消费。空白退款保留为未知。 */
export function depositBalance(deposit:string,refund:string) {
  const paid = ledgerAmount(deposit);
  const remaining = paid-ledgerAmount(refund);
  if (!(paid>0) || !Number.isFinite(remaining) || remaining<0) return null;
  return remaining ? `待核 ${(remaining/100).toFixed(2)} 元` : "押金已退齐";
}

/** 行李提取按整数件计，未填写取回数表示尚未提取。 */
export function bagsLeft(total:string,collected:string) {
  if (!/^[1-9]\d{0,2}$/.test(total) || !/^\d{0,3}$/.test(collected)) return null;
  const left = Number(total)-Number(collected);
  return left>=0 ? left : null;
}
