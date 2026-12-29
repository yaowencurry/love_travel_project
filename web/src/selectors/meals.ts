import { divideCents, proportionalCents } from "./budgetSplit";
import { expenseSum } from "./expenseSum";

export type Dish={name:string;count:number;price:number;guests:number[]};
export const money=(cents:number)=>(cents/100).toFixed(2);
export function mealPrice(raw:string) {
  if (!raw.trim()) return 0;
  const {amount}=expenseSum(raw);
  return amount===undefined || raw.includes("\n")?NaN:Math.round(amount*100);
}

/** 同一道菜按名单顺序分余分，重选参与者不改变排序。整单活动按原价占比分摊。 */
export function mealBill(dishes:Dish[],size:number,discount:string,service:string) {
  const base=Array<number>(size).fill(0);
  const rows=dishes.map(dish=>{
    const {extra,base:share}=divideCents(dish.price*dish.count,dish.guests.length);
    const amounts=Array<number>(size).fill(0);
    [...dish.guests].sort((left,right)=>left-right).forEach((guest,index)=>{
      amounts[guest]=share+Number(index<extra);
      base[guest]+=amounts[guest];
    });
    return amounts;
  });
  const subtotal=base.reduce((sum,amount)=>sum+amount,0);
  const off=mealPrice(discount),fee=mealPrice(service);
  const total=subtotal-off+fee;
  const issue=!Number.isSafeInteger(total)?"请核对金额，最多两位小数":off>subtotal?"优惠超出菜品总价":
    subtotal>1e10 || total>1e10?"合计超过 1 亿元":"";
  return {rows,base,total,subtotal,issue,due:issue?[]:proportionalCents(total,base)};
}

/** 每份个人清单只携带本人参与的菜品和费用，不列其他人姓名或代付信息。 */
export function personalMenu(dishes:Dish[],bill:ReturnType<typeof mealBill>,guest:number,name:string) {
  const lines=[`${name}的餐单`];
  dishes.forEach((dish,index)=>{
    if (dish.guests.includes(guest)) lines.push(`${dish.name} · 分担 ${money(bill.rows[index][guest])} 元`);
  });
  lines.push(`优惠及服务费调整 ${money(bill.due[guest]-bill.base[guest])} 元`,`应付 ${money(bill.due[guest])} 元`);
  return lines.join("\n");
}
