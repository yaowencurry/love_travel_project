import { expenseSearch } from "./expenseSearch";
import { expenseSum } from "./expenseSum";
import type { ActualExpense } from "../types";

export const orders = ["原始顺序","消费日期从晚到早","消费日期从早到晚","金额从高到低","金额从低到高"];
export const emptyView = {query:"",start:"",end:"",minimum:"",maximum:"",category:"",order:orders[0]};
export type LedgerView = typeof emptyView;

/** 拒绝残缺或已不兼容的本机数据，不能把任意反序列化对象当成可用筛选。 */
export function validView(value:unknown):value is LedgerView {
  if (!value || typeof value!=="object") return false;
  const fields = new Map(Object.entries(value));
  return fields.size===Object.keys(emptyView).length && Object.keys(emptyView).every(key=>typeof fields.get(key)==="string")
    && orders.includes(fields.get("order"));
}

/** 空白与零元分开处理，非法金额不参与查询，防止误导出全部支出。 */
export function ledgerAmount(input:string) {
  const {amount} = expenseSum(input);
  return amount===undefined || input.includes("\n") ? NaN : Math.round(amount*100);
}

export function ledgerView(entries:ActualExpense[],categories:Record<string,string>,view:LedgerView) {
  const {query,start,end,minimum,maximum,category,order} = view;
  const low = minimum.trim() ? ledgerAmount(minimum) : 0;
  const high = maximum.trim() ? ledgerAmount(maximum) : 10000000000;
  const error = start && end && start>end ? "起日不能晚于止日" :
    !Number.isFinite(low+high) ? "金额请填非负数，最多两位小数且不超过 1 亿元" :
    low>high ? "最低金额不能高于最高金额" : "";
  const active = !!(query.trim() || start || end || minimum.trim() || maximum.trim() || category || order!==orders[0]);
  const matches = expenseSearch(entries,categories,query).matches.filter(({item})=>{
    if (error || (category && category!==item.category) || item.cents<low || item.cents>high) return false;
    if (!start && !end) return true;
    return item.spent_on && (!start || start<=item.spent_on) && (!end || item.spent_on<=end);
  });
  // 只排序筛选后的副本。同值保持原顺序，无日期始终放在末尾。
  matches.sort(({item:left},{item:right})=>{
    if (order===orders[3]) return right.cents-left.cents;
    if (order===orders[4]) return left.cents-right.cents;
    if (order===orders[0]) return 0;
    if (!left.spent_on || !right.spent_on) return Number(!!right.spent_on)-Number(!!left.spent_on);
    return (order===orders[1] ? -1 : 1)*left.spent_on.localeCompare(right.spent_on);
  });
  const sums = new Map<string,number>();
  for (const {item} of matches) sums.set(item.category,(sums.get(item.category) ?? 0)+item.cents);
  const cents = matches.reduce((total,{item})=>total+item.cents,0);
  const breakdown = Array.from(sums,([key,amount])=>({key,amount,share:cents ? (100*amount/cents).toFixed(1) : "0.0"}))
    .sort((left,right)=>right.amount-left.amount);
  return {matches,cents,breakdown,active,error};
}
