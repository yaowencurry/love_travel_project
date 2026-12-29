import { useState } from "react";
import { Button } from "antd";
import { downloadText } from "../downloadText";
import { settlement } from "../selectors/budgetSplit";
import { mealBill, mealPrice, money, personalMenu, type Dish } from "../selectors/meals";

/** 合付只在金额相符时展示建议。菜单变动时重新核对差额，不向账本提交。 */
function Payments({names,due,total,paid,setPaid}:{names:string[];due:number[];total:number;paid:string[];setPaid:(values:string[])=>void}) {
  const cents=paid.map(mealPrice);
  const delta=total-cents.reduce((sum,value)=>sum+value,0);
  const transfers=delta===0?settlement(due,cents):null;
  return <details>
    <summary>多人合付</summary>
    {names.map((name,index)=><label key={name}>{name}已付<input inputMode="decimal" placeholder="0" value={paid[index]}
      onChange={event=>setPaid(paid.map((old,key)=>key===index?event.target.value:old))}/></label>)}
    {!Number.isFinite(delta)?<p>请核对已付金额</p>:delta!==0?<p>{delta>0?"还差":"多付"} {money(Math.abs(delta))} 元</p>:
      transfers?.length?transfers.map(item=><p key={`${item.from}-${item.to}`}>{names[item.from]}补给{names[item.to]} {money(item.cents)} 元</p>):<p>已结清</p>}
  </details>;
}

/** 点单仅保留在当前同行名单中。每道菜至少有一位参与人，可以撤回最近一次撤菜。 */
export function MealTools({names}:{names:string[]}) {
  // 优惠输入暂时无效时结算区会隐藏，垫付数据仍随当前名单保留。
  const [paid,setPaid]=useState(names.map(()=>""));
  const [dishes,setDishes]=useState<Dish[]>([]);
  const [removed,undo]=useState<Dish>();
  const [name,setName]=useState("");
  const [price,setPrice]=useState("");
  const [count,setCount]=useState("1");
  const [discount,setDiscount]=useState("");
  const [fee,setFee]=useState("");
  const [guest,select]=useState(0);
  const bill=mealBill(dishes,names.length,discount,fee);
  const valid=name.trim() && mealPrice(price)>0 && /^[1-9]\d?$/.test(count);
  function add() {
    if (!valid) return;
    setDishes([...dishes,{name:name.trim(),price:mealPrice(price),count:+count,guests:names.map((_,index)=>index)}]);
    setName("");setPrice("");setCount("1");
  }
  function update(index:number,patch:Partial<Dish>) {
    setDishes(dishes.map((dish,key)=>key===index?{...dish,...patch}:dish));
  }
  const menu=bill.issue?"":personalMenu(dishes,bill,guest,names[guest]);
  return <div className="meal-tools">
    <p>临时试算，刷新后清空。单位为元，最多两位小数，每道 1 至 99 份。</p>
    <label>菜名<input value={name} maxLength={40} onChange={event=>setName(event.target.value)}/></label>
    <label>每份单价<input inputMode="decimal" value={price} onChange={event=>setPrice(event.target.value)}/></label>
    <label>点餐数量<input inputMode="numeric" value={count} onChange={event=>setCount(event.target.value)}/></label>
    <Button disabled={!valid} onClick={add}>加入菜单</Button>
    {removed && <Button onClick={()=>{setDishes([...dishes,removed]);undo(undefined)}}>恢复上道菜</Button>}
    {dishes.map((dish,index)=><fieldset key={index}>
      <legend>{dish.name} × {dish.count} · {money(dish.price*dish.count)} 元</legend>
      <Button disabled={dish.count===99} onClick={()=>update(index,{count:dish.count+1})}>增加一份</Button>
      <Button disabled={dish.count===1} onClick={()=>update(index,{count:dish.count-1})}>减少一份</Button>
      <Button onClick={()=>{undo(dish);setDishes(dishes.filter((_,key)=>key!==index))}}>撤下这道菜</Button>
      <div>一起吃的人</div>
      {names.map((person,key)=>{
        const checked=dish.guests.includes(key);
        return <label key={person}><input type="checkbox" aria-label={`${dish.name} · ${person}`} checked={checked}
          disabled={checked && dish.guests.length===1} onChange={()=>update(index,{guests:checked?dish.guests.filter(value=>value!==key):[...dish.guests,key]})}/>{person} </label>;
      })}
    </fieldset>)}
    {!!dishes.length && <>
      <p>菜品共 {money(bill.subtotal)} 元。优惠和服务费按各人菜价占比分摊。</p>
      <label>整单优惠<input inputMode="decimal" value={discount} onChange={event=>setDiscount(event.target.value)}/></label>
      <label>整单服务费<input inputMode="decimal" value={fee} onChange={event=>setFee(event.target.value)}/></label>
      {bill.issue?<output>{bill.issue}</output>:<>
        <output>实付 {money(bill.total)} 元</output>
        {names.map((person,key)=><div key={person}>{person}应付 {money(bill.due[key])} 元</div>)}
        <Payments names={names} due={bill.due} total={bill.total} paid={paid} setPaid={setPaid}/>
        <select aria-label="查看个人餐单" value={guest} onChange={event=>select(+event.target.value)}>
          {names.map((person,index)=><option key={person} value={index}>{person}</option>)}
        </select>
        <p style={{whiteSpace:"pre-line"}}>{menu}</p>
        <Button onClick={()=>downloadText("个人餐单.txt",menu)}>下载个人餐单</Button>
      </>}
    </>}
  </div>;
}
