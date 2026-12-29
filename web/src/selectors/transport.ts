import type { Tool } from "./requestTools";
import { minuteOfDay } from "./visits";
import { mealPrice, money } from "./meals";

const whole=(text:string)=>/^\d{1,4}$/.test(text)?Number(text):NaN;
const rows=(text:string)=>text.split("\n").map(line=>line.trim()).filter(Boolean);

/** 使用票面对应日期的 UTC 偏移，避免套用当前设备时区或当前夏令时。 */
function instant(raw:string) {
  const match=raw.trim().match(/^(\d{4}-\d\d-\d\d) (\d\d:\d\d) ([+-])(\d\d):(\d\d)$/);
  if (!match) return NaN;
  const [,date,time,sign,hours,minutes]=match;
  const day=Date.parse(date);
  if (!Number.isFinite(day)||!new Date(day).toISOString().startsWith(date)||+minutes>=60||+hours*60+ +minutes>840) return NaN;
  return day/60000+minuteOfDay(time)-(sign==="+"?1:-1)*(+hours*60+ +minutes);
}
const duration:Tool={
  name:"跨时区耗时",fields:["出发日期、时刻、UTC 偏移，如 2027-01-02 01:00 +08:00","到达日期、时刻、UTC 偏移，如 2027-01-01 23:30 -05:00"],
  preview([from,to]) {
    const elapsed=instant(to)-instant(from);
    return elapsed>0?{text:`实际相隔 ${Math.floor(elapsed/60)} 小时 ${elapsed%60} 分钟`}:{issue:"请按示例填写两地当地日期、时间和当日偏移，到达须晚于出发"};
  },
};

/** 适用于同日固定间隔。末班时间作为上界，不把未排班的时间当成发车点。 */
const shuttle:Tool={
  name:"接驳班次",fields:["首班时间","末班时间","固定间隔分钟","抵达时间","取行李及步行分钟"],
  preview([first,last,spacing,arrival,walk]) {
    const start=minuteOfDay(first),end=minuteOfDay(last),ready=minuteOfDay(arrival)+whole(walk),gap=whole(spacing);
    if (!(end>=start && gap>0 && Number.isFinite(ready))) return {issue:"请填写同日首末班、抵达时刻、正整数间隔和非负步行分钟"};
    const next=start+Math.max(0,Math.ceil((ready-start)/gap))*gap;
    if (next>end) return {text:"到站时已无当日班次"};
    const clock=[Math.floor(next/60),next%60].map(value=>String(value).padStart(2,"0")).join(":");
    return {text:`最早可搭 ${clock}，到站等候 ${next-ready} 分钟。按固定间隔估算，请以现场为准。`};
  },
};

/** 件数和每件限重分开核对，不能用其他箱子的剩余额度抵消超重。 */
const bags:Tool={
  name:"逐件托运",fields:["免费件数","每件限重（公斤）","每行一个名称和公斤数，如 红箱 24.5"],
  preview([free,limit,raw]) {
    const weight=(text:string)=>/^\d{1,3}(\.\d{1,2})?$/.test(text)?Math.round(+text*100):NaN;
    const items=rows(raw),max=weight(limit);
    if (!items.length || !(whole(free)>=0 && max>0)) return {issue:"请填写件数、限重和各件重量"};
    const excess=[];
    for (const item of items) {
      const split=item.lastIndexOf(" ");
      const grams=weight(item.slice(split+1));
      if (split<1 || !(grams>0)) return {issue:`请核对行李：${item}`};
      if (grams>max) excess.push(`${item.slice(0,split)}超重 ${(grams-max)/100} 公斤`);
    }
    return {text:`共 ${items.length} 件，超额 ${Math.max(0,items.length-Number(free))} 件\n${excess.join("\n")||"没有单件超重"}`};
  },
};

/** 只按额外件数比价，不合并超重、超尺寸或其他收费。 */
const excess:Tool={
  name:"额外行李费",fields:["托运总件数","免费托运件数","预购每件（元）","现场每件（元）"],
  preview([bags,free,early,late]) {
    const count=Math.max(0,whole(bags)-whole(free));
    const prepaid=mealPrice(early)*count,counter=mealPrice(late)*count;
    if (!early.trim()||!late.trim()||!Number.isFinite(prepaid+counter)) return {issue:"请核对件数和两种单价"};
    const saving=prepaid===counter?"两者同价":`${prepaid<counter?"预购":"现场"}少花 ${money(Math.abs(prepaid-counter))} 元`;
    return {text:`额外 ${count} 件，预购 ${money(prepaid)} 元，现场 ${money(counter)} 元，${saving}。不含超重费。`};
  },
};

/** 枚举第一种车型台数，按剩余乘客与行李同时约束第二种。每辆至少一位乘客。 */
const pickup:Tool={
  name:"接送用车",fields:["乘客人数","箱子数量","两种车型，每行填可载人数、箱数和每车元价，如 4 2 80"],
  preview([group,luggage,raw]) {
    const people=whole(group),bags=whole(luggage);
    const cars=rows(raw).map(line=>line.split(/\s+/));
    if (!(people>0&&people<=100&&bags>=0) || cars.length!==2 ||
      cars.some(([seats,space,fare,...extra])=>extra.length || !fare || !(whole(seats)>0&&whole(space)>0&&mealPrice(fare)>0)))
      return {issue:"请填 1 至 100 位乘客、非负整数箱数及两种车型的正数容量和价格"};
    const [first,second]=cars.map(([seats,space,fare])=>({seats:+seats,space:+space,fare:mealPrice(fare)}));
    let cost=Infinity,choice="";
    for (let left=0;left<=people;left++) {
      const right=Math.max(0,Math.ceil((people-left*first.seats)/second.seats),Math.ceil((bags-left*first.space)/second.space));
      const price=left*first.fare+right*second.fare;
      if (left+right<=people && price<cost) {
        choice=`第一种 ${left} 辆，第二种 ${right} 辆`;
        cost=price;
      }
    }
    return choice?{text:`${choice}，合计 ${money(cost)} 元。请确认满座时的行李容量。`}:{issue:"每车至少一位乘客时无法装下，请换车型"};
  },
};
export const transport=[duration,shuttle,bags,excess,pickup];
