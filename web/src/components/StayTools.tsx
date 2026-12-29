import { useRef, useState } from "react";
import { Button, Popconfirm } from "antd";
import { useLocalPairs } from "../hooks/useLocalPairs";
import { allocateRooms, bagsLeft, depositBalance } from "../selectors/stayTools";

type Notes = ReturnType<typeof useLocalPairs>;

function Rooms({travelers}:{travelers?:number}) {
  const [people,setPeople] = useState(travelers ? String(travelers) : "");
  const [capacity,setCapacity] = useState("");
  const rooms = allocateRooms(people,capacity);
  return <>
    <p className="meta-line">假设每间上限相同，入住人数和儿童政策请向酒店核实。仅试算，不修改订单。</p>
    <label>入住人数 <input size={4} inputMode="numeric" value={people} onChange={event=>setPeople(event.target.value)}/></label>
    <label>每间最多人数 <input size={4} inputMode="numeric" value={capacity} onChange={event=>setCapacity(event.target.value)}/></label>
    {rooms ? <output>至少 {rooms.length} 间 · 建议每间 {rooms.join("、")} 人</output> : <small>请填写 1 至 999 的整数。</small>}
  </>;
}

function Deposit({values,change}:Notes) {
  const paid = values.get("deposit") ?? "";
  const refunded = values.get("refunded") ?? "";
  const balance = depositBalance(paid,refunded);
  return <>
    <p className="meta-line">仅核对人民币押金，未收到退款请填 0。此记录不进入实付账本。</p>
    <label>已交押金 <input inputMode="decimal" size={9} value={paid} onChange={event=>change("deposit",event.target.value)}/></label>
    <label>已退押金 <input inputMode="decimal" size={9} value={refunded} onChange={event=>change("refunded",event.target.value)}/></label>
    {balance ? <output>{balance}</output> : <small>请填正押金和不超过押金的已退金额，最多两位小数。</small>}
  </>;
}

function Luggage({values,change}:Notes) {
  const total = values.get("total") ?? "";
  const taken = values.get("taken") ?? "";
  const time = values.get("pickup") ?? "";
  const left = bagsLeft(total,taken);
  return <>
    <p className="meta-line">按当地时间记录，未取回可留空。不会设置系统闹钟，请勿填写取件密码。</p>
    <label>寄存位置 <input maxLength={60} value={values.get("location") ?? ""} onChange={event=>change("location",event.target.value)}/></label>
    <label>寄存件数 <input size={4} inputMode="numeric" value={total} onChange={event=>change("total",event.target.value)}/></label>
    <label>计划取回时间 <input type="datetime-local" value={time} onChange={event=>change("pickup",event.target.value)}/></label>
    <label>已取回件数 <input size={4} inputMode="numeric" value={taken} onChange={event=>change("taken",event.target.value)}/></label>
    {left===null ? <small>寄存件数应为 1 至 999，已取回不能超过寄存件数。</small> :
      <output>{left ? `还剩 ${left} 件${time?" · "+time.replace("T"," "):""}` : "已全部取回"}</output>}
  </>;
}

const phrases = [
  ["办理入住","您好，我想办理入住。","Hello, I’d like to check in."],
  ["询问寄存","退房后可以寄存行李吗？","Could I leave my luggage here after check-out?"],
  ["询问早餐","请问早餐在哪里，几点开始？","Where is breakfast served, and what time does it start?"],
  ["询问退房","请问最晚几点退房？","What time is check-out?"],
  ["索取收据","请给我一份住宿收据。","Could I have a receipt for my stay, please?"],
  ["安静房间","请问有安静一些的房间吗？","Do you have a quieter room available?"],
];

/** 用原生模态层遮住旁边的预订和金额，展示固定短句，不上传文字或调用翻译服务。 */
function PhraseCard() {
  const dialog = useRef<HTMLDialogElement>(null);
  const [index,setIndex] = useState(0);
  const [,chinese,english] = phrases[index];
  return <>
    <select aria-label="沟通内容" value={index} onChange={event=>setIndex(Number(event.target.value))}>
      {phrases.map(([name],position)=><option key={name} value={position}>{name}</option>)}
    </select>
    <Button size="small" onClick={()=>dialog.current?.showModal()}>出示中英对照</Button>
    <dialog ref={dialog} className="hotel-phrase" aria-label="酒店沟通卡">
      <Button onClick={()=>dialog.current?.close()}>收起沟通卡</Button>
      <p lang="en">{english}</p>
      <p>{chinese}</p>
    </dialog>
  </>;
}

const checks = ["充电器","床头和枕下","衣柜与抽屉","浴室洗漱包","保险箱","冰箱","房卡与钥匙"];

/** 检查进度与行李打包互不影响，重做只删除本次住宿的检查项。 */
function Sweep({values,change}:Notes) {
  const [pending,setPending] = useState(false);
  const done = new Set((values.get("sweep") ?? "").split("\n").filter(name=>checks.includes(name)));
  return <>
    <output>已检查 {done.size} / {checks.length}</output>
    <label><input type="checkbox" checked={pending} onChange={event=>setPending(event.target.checked)}/>仅看未检查</label>
    {checks.filter(name=>!pending || !done.has(name)).map(name=><label key={name}>
      <input type="checkbox" aria-label={`检查${name}`} checked={done.has(name)} onChange={event=>{
        const next = new Set(done);
        if (event.target.checked) next.add(name);
        else next.delete(name);
        change("sweep",[...next].join("\n"));
      }}/> {name}
    </label>)}
    <Popconfirm title={`清空这次入住的 ${done.size} 项检查进度？`} okText="确认清零" cancelText="保留进度" onConfirm={()=>change("sweep","")}>
      <Button size="small" disabled={!done.size}>重做退房检查</Button>
    </Popconfirm>
  </>;
}

export function StayTools({storage,travelers}:{storage:string;travelers?:number}) {
  const notes = useLocalPairs(storage);
  const [index,setIndex] = useState(0);
  const tools = [
    {name:"房间分配",body:<Rooms travelers={travelers}/>},
    {name:"押金记录",body:<Deposit {...notes}/>},
    {name:"行李寄取",body:<Luggage {...notes}/>},
    {name:"前台沟通",body:<PhraseCard/>},
    {name:"退房检查",body:<Sweep {...notes}/>},
  ];
  return <details className="stay-tools">
    <summary>入住小助手</summary>
    <p className="meta-line">押金、寄取和退房检查仅按本次入住保存在此浏览器。</p>
    <select aria-label="酒店工具" value={index} onChange={event=>setIndex(Number(event.target.value))}>
      {tools.map((tool,position)=><option key={tool.name} value={position}>{tool.name}</option>)}
    </select>
    {tools[index].body}
    {notes.failed && <div role="alert">本机记录存取失败，离开页面可能丢失更改。</div>}
  </details>;
}
