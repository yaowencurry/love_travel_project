import { Checklist } from "./Checklist";
import { useState } from "react";
import { Button, Drawer } from "antd";
import type { AgentSession } from "../types";
import { context, validate, type Mission, type Context } from "./model";
import { topics } from "./registry";
import "./companion.css";

/** 只在打开抽屉时计算。搜索与分类互斥，避免选中项被筛掉后继续操作旧结果。 */
export function Companion({session}:{session:AgentSession}) {
  const [open,setOpen]=useState(false);
  return <>
    <Button size="small" onClick={()=>setOpen(true)}>随行助手</Button>
    <Drawer width="min(480px, 100vw)" title="随行助手" open={open} onClose={()=>setOpen(false)}>
      {open && <Picker key={session.id} ctx={context(session)}/>}
    </Drawer>
  </>;
}

function Picker({ctx}:{ctx:Context}) {
  const [auto,inspect]=useState(false);
  const [topic,choose]=useState(0);
  const [search,find]=useState("");
  const [title,pick]=useState("");
  const term=search.trim().toLowerCase();
  const list=term?topics.flatMap(t=>t.missions).filter(m=>
    (m.title+" "+m.purpose).toLowerCase().includes(term)):topics[topic].missions;
  const current=list.find(m=>m.title===title)??list[0];
  return <section className="companion">
    <Button aria-pressed={auto} onClick={()=>inspect(!auto)}>{auto?"返回单项任务":"一键巡检"}</Button>
    {auto?<Checklist key={ctx.session.updated_at} ctx={ctx}/>:<>
    <input type="search" aria-label="搜索随行任务" placeholder="搜索任务，如核对天数" value={search}
      onChange={e=>{find(e.target.value);pick("");}}/>
    <select aria-label="任务分类" value={term?"":topic} onChange={e=>{choose(+e.target.value);find("");pick("");}}>
      {term && <option value="" disabled>全部分类 · {list.length} 个结果</option>}
      {topics.map((item,i)=><option key={item.label} value={i}>{item.label}</option>)}
    </select>
    {current?<><select aria-label="随行任务" value={current.title} onChange={e=>pick(e.target.value)}>
      {list.map(m=><option key={m.title}>{m.title}</option>)}
    </select>
    <Run key={current.title} mission={current} ctx={ctx}/></>:<p role="status">没有匹配的任务，试试更短的关键词。</p>}
    </>}
    <small>依据当前归档在本机推算。不会更改原行程或代你预订。</small>
  </section>;
}

/** 输入有变就撤下过期步骤；结果稳定后再允许勾选，防止上一组进度误套到新内容。 */
function Run({mission:m,ctx}:{mission:Mission;ctx:Context}) {
  const [data,set]=useState(()=>m.fields.map(()=>""));
  const [touched,touch]=useState<number[]>([]);
  const values=data.map(v=>v.trim());
  const issues=m.fields.map((f,i)=>validate(f,values[i]));
  const result=issues.some(Boolean)?null:m.plan(ctx,values);
  return <div className="mission">
    <p>{m.purpose}</p>
    {m.fields.map((f,i)=>{
      const props={value:data[i],placeholder:f.example,"aria-label":f.label,
        "aria-invalid":!!issues[i]&&touched.includes(i),
        onBlur:()=>touch(old=>old.includes(i)?old:[...old,i]),
        onChange:(e:React.ChangeEvent<HTMLInputElement|HTMLTextAreaElement>)=>{
          set(data.map((v,j)=>i===j?e.target.value:v));
        }};
      return <label key={f.label}>{f.label}
        {f.kind==="lines"?<textarea {...props} maxLength={2000} rows={3}/>:<input {...props} maxLength={120}
          inputMode={f.kind==="count"?"numeric":f.kind==="money"?"decimal":"text"}/>}
        {issues[i]&&(data[i]||touched.includes(i))&&<span role="alert">{issues[i]}</span>}
      </label>;
    })}
    {typeof result==="string"?<p role="status">{result}</p>:result?.length?
      <Steps key={JSON.stringify(result)} lines={result} mission={m}/>:<p role="status">{result?"暂无可执行项":"填完后自动生成步骤"}</p>}
  </div>;
}

/** 一次执行一步，允许退回误操作。切换时使用短淡入，减少动态模式保持静止。 */
function Steps({lines,mission}:{lines:string[];mission:Mission}) {
  const [index,move]=useState(0);
  return <section className="next-action">
    <progress aria-label="任务进度" max={lines.length} value={index}/>
    <div role="status" aria-live="polite"><div key={index} className="action-text">
      <small>已完成 {index} / {lines.length}</small>
      <p>{lines[index]??"本项已完成"}</p>
    </div></div>
    {index<lines.length && <Button type="primary" onClick={()=>move(index+1)}>{index>0&&index===lines.length-1&&mission.challenge?"结束本局":mission.action}</Button>}
    {index>0 && <Button type="link" onClick={()=>move(index-1)}>撤销上一步</Button>}
    {!mission.challenge && lines.length>1 && <details><summary>查看全部步骤</summary>
      <ol>{lines.map((line,i)=><li key={i} aria-current={i===index?"step":undefined}>{i<index?"✓ ":""}{line}</li>)}</ol>
    </details>}
  </section>;
}
