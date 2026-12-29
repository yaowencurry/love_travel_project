import type { AgentSession } from "../types";

/** 只读归档。时刻、地名和估价来自现有行程，不向外部服务发送用户资料。 */
export function context(session:AgentSession) {
  const plan=session.snapshots.at(-1);
  const days=plan?.itinerary ?? [];
  const req=session.trip_request;
  const bookings=[...(session.reservations ?? [])].sort((a,b)=>
    a.date.localeCompare(b.date)||a.deadline.localeCompare(b.deadline));
  const places=session.slot_places ?? {};
  const slots=days.flatMap(d=>(["morning","afternoon","evening"] as const).map((part,i)=>{
    const key=d.day+"/"+part;
    return {day:d.day,key,label:"第"+d.day+"天"+["上午","下午","晚上"][i],
      text:d[part].trim(),place:places[key],leave:session.slot_departures?.[key]};
  }));
  const bag=session.packing_items ?? [];
  const unpacked=bag.filter(item=>!session.packed_items?.includes(item));
  const expenses=session.actual_expenses ?? [];
  return {session,plan,days,req,bookings,slots,bag,unpacked,expenses,
    spent:expenses.reduce((total,item)=>total+item.cents,0),
    meals:plan?.meal_recommendations ?? [],photos:plan?.photo_spots ?? [],
    destination:req?.destination || session.display_name || "目的地"};
}
export type Context=ReturnType<typeof context>;
export type Field={label:string;example:string;min?:number;max?:number;kind:"count"|"money"|"lines"|"time"|"text"};
export type Mission={
  // 明确每次点击的动作，挑战类不允许预览后续答案。
  action:string; challenge?:boolean;
  title:string; purpose:string; fields:Field[];
  /** 返回按执行顺序排列的动作，资料不够时返回具体的补充说明。 */
  plan:(ctx:Context,values:string[])=>string[]|string;
};
export type Topic={label:string;missions:Mission[]};

/** 金额最多两位小数，时刻按当地日历时间处理，清单去除空白行。 */
export function validate(field:Field,value:string) {
  const {label,kind,min=1,max=99999}=field;
  if (!value.trim()) return "请填写"+label;
  if (kind==="lines" && rows(value).length<min) return label+"至少需要 "+min+" 行";
  if (kind==="time" && !/^([01]\d|2[0-3]):[0-5]\d$/.test(value)) return "请按 09:30 的格式填写"+label;
  if (kind==="money" || kind==="count") {
    const valid=kind==="money"?/^\d+(\.\d{1,2})?$/:/^\d+$/;
    if (!valid.test(value)||+value<min||+value>max)
      return label+"应为 "+min+" 到 "+max+(kind==="money"?" 之间的金额，最多两位小数":" 之间的整数");
  }
  return "";
}
export const rows=(value:string)=>value.split("\n").map(t=>t.trim()).filter(Boolean);
export const mins=(value:string)=>Number(value.slice(0,2))*60+Number(value.slice(3,5));
export function clock(value:number) {
  const day=Math.floor(value/1440), local=value-day*1440;
  const pad=(n:number)=>String(n).padStart(2,"0");
  return (day?(day<0?"提前":"顺延")+Math.abs(day)+"天 ":"")+pad(Math.floor(local/60))+":"+pad(local%60);
}
/** 所有结算先按分取整，余数交给前几份，确保分摊总额守恒。 */
export const cents=(amount:string|number)=>Math.round(+amount*100);
export const yuan=(amount:number)=>(Math.round(amount)/100).toFixed(2)+" 元";
export const share=(sum:number,n:number,i:number)=>Math.floor(sum/n)+(i<sum%n?1:0);
