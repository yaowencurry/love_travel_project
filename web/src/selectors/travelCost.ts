import { expenseSum } from "./expenseSum";

/** 只允许明确产生单笔金额的试算返回可填入值。比价和现金盘点始终只读。 */
export type Estimate = {message:string; valid?:boolean; amount?:string};
export type CostDraft = Record<string,string>;
const money = (cents:number)=>(cents/100).toFixed(2);

/** 与账本复用单笔金额上限和精度。比例、里程与数量也转成百分之一单位运算。 */
function hundredths(value:string|undefined) {
  if (!value || value.includes("\n")) return NaN;
  const {amount} = expenseSum(value);
  return amount===undefined ? NaN : Math.round(amount*100);
}

/** 先算折后价并四舍五入到分，再扣固定券，抵扣不产生负金额。 */
export function discounted(draft:CostDraft):Estimate {
  const price = hundredths(draft.original);
  const rate = hundredths(draft.rate);
  const voucher = draft.coupon?.trim() ? hundredths(draft.coupon) : 0;
  if (!(price>0 && rate>0 && rate<=1000 && voucher>=0)) return {message:"请填正原价、0 以上至 10 折和非负抵扣，最多两位小数。"};
  const net = Math.max(0, Math.round(price*rate/1000)-voucher);
  return {valid:true,message:`折后实付 ${money(net)} 元 · 省 ${money(price-net)} 元`,amount:net ? money(net) : undefined};
}

/** 比较交叉乘积，避免先显示到分再比较造成误判。大额乘积可能超出安全整数。 */
export function unitPrice(draft:CostDraft):Estimate {
  const [left,units,right,other] = [draft.left,draft.units,draft.right,draft.other].map(hundredths);
  if (![left,units,right,other].every(value=>value>0)) return {message:"总价和数量须大于零，最多两位小数。"};
  const diff = BigInt(left)*BigInt(other)-BigInt(right)*BigInt(units);
  const result = diff===0n ? "单价相同" : diff>0n ? "乙更划算" : "甲更划算";
  return {valid:true,message:`${result} · 每单位约甲 ${(left/units).toFixed(4)} 元，乙 ${(right/other).toFixed(4)} 元`};
}

/** 里程与百公里耗油量均放大一百倍，最终升数的分母为一百万。仅最终费用取整。 */
export function fuelCost(draft:CostDraft):Estimate {
  const [distance,litres,price] = [draft.distance,draft.litres,draft.price].map(hundredths);
  if (!(distance>0 && distance<=10000000 && litres>0 && litres<=100000 && price>0)) {
    return {message:"请填正数，最多两位小数。单程不超过 10 万公里，百公里油耗不超过 1000 升。"};
  }
  const volume = distance*litres*(draft.roundTrip ? 2 : 1);
  const cents = Number((BigInt(volume)*BigInt(price)+500000n)/1000000n);
  if (cents>10000000000) return {message:"估算超过账本上限 1 亿元。"};
  return {valid:true,message:`约 ${(volume/1000000).toFixed(2)} 升 · 油费 ${money(cents)} 元`,amount:cents ? money(cents) : undefined};
}

export const notes = [10000,5000,2000,1000,500,100,50,10];

/** 只累加整数张数，任何一项录错都停止展示合计，避免把部分小计当成总额。 */
export function cashCount(draft:CostDraft):Estimate {
  const quantities = notes.map(value=>draft[value]?.trim() || "0");
  if (quantities.some(value=>!/^\d{1,5}$/.test(value))) return {message:"每种面额请填 0 至 99999 的整数。"};
  const total = notes.reduce((sum,value,index)=>sum+value*Number(quantities[index]),0);
  return {valid:true,message:`共 ${money(total)} 元 · ${quantities.reduce((sum,value)=>sum+Number(value),0)} 张或枚`};
}

/** 只比较用户明确输入的景点，不对有效期和涵盖范围做假设。 */
export function passCost(draft:CostDraft):Estimate {
  const price = hundredths(draft.pass);
  const {amount,error,count} = expenseSum(draft.tickets ?? "");
  if (error) return {message:error};
  if (!(price>0) || amount===undefined) return {message:"请填正套票价格及计划游玩的单买票价。"};
  const total = Math.round(amount*100);
  const result = total===price ? "两种买法同价" : `${total>price?"套票":"单买"}省 ${money(Math.abs(total-price))} 元`;
  return {valid:true,message:`${count} 项单买 ${money(total)} 元 · ${result}`};
}
