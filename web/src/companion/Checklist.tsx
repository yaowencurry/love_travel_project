import { downloadText } from "../downloadText";
import { Replan } from "./Replan";
import { useContext, useState } from "react";
import { Button } from "antd";
import type { Context } from "./model";
import { review } from "./review";

/** 从当前归档重新推导，空结果及提示文案不当作任务。各项可展开核对原始依据。 */
export function Checklist({ctx}:{ctx:Context}){
  // 到场窗口优先，其次是日期一致性。稳定排序保留同级原次序。
  const replan=useContext(Replan);
  const [urgent,sort]=useState(false);
  const priority=["预订提前量排查","核对天数","天气覆盖检查"];
  const importance=(name:string)=>priority.includes(name)?priority.indexOf(name):priority.length;
  // 只保存任务标题，按行程版本隔离；浏览器禁用存储时仍能继续本次核对。
  const key="trip-check:"+ctx.session.id;
  const version=ctx.session.updated_at;
  const [failed,warn]=useState(false);
  const [done,setDone]=useState<string[]>(()=>{
    try{
      const data:unknown=JSON.parse(localStorage.getItem(key)||"null");
      if(data&&typeof data==="object"&&"version" in data&&data.version===version&&"items" in data&&Array.isArray(data.items)){
        const items:unknown[]=data.items;
        return Array.from(new Set(items.filter((x):x is string=>typeof x==="string"&&review.some(m=>m.title===x))));
      }
    }catch{ /* 无痕模式和损坏记录均回到未核对，下一次操作重新写入。 */ }
    return [];
  });
  function finish(items:string[]){
    setDone(items);
    try{localStorage.setItem(key,JSON.stringify({version,items}));warn(false);}
    catch{warn(true);}
  }
  const [term,search]=useState("");
  const [single,focus]=useState(false);
  const [later,defer]=useState<string[]>([]);
  const [compact,hide]=useState(false);
  const [schedule,attach]=useState(false);
  const [brief,show]=useState(false);
  const tasks=review.flatMap(m=>{
    const result=m.plan(ctx,[]);
    return typeof result==="string"||!result.length?[]:[{name:m.title,steps:result}];
  });
  if(urgent)tasks.sort((a,b)=>importance(a.name)-importance(b.name));
  // 本次稍后处理的组置底；从不伪造已完成状态。
  tasks.sort((a,b)=>later.indexOf(a.name)-later.indexOf(b.name));
  const visible=tasks.filter(t=>!done.includes(t.name)&&
    [t.name,...t.steps].some(s=>s.toLowerCase().includes(term.trim().toLowerCase())));
  // 仅用户主动选择才带上时段正文，不拼接笔记链接、订单对象或完整行程快照。
  const original=schedule?"\n原安排如下：\n"+ctx.slots.map(s=>s.label+" "+s.text).join("\n"):"";
  // 仅在预览首次打开时选中文本，不让自动选择干扰继续筛选和键盘操作。
  const draft="请复核"+ctx.destination+"的原计划，不代订，不改动未涉及的安排。以下疑点请逐项给出调整建议：\n"+
      visible.map(t=>compact?t.name:t.name+"："+t.steps.join("；")).join("\n")+original;
  return <div className="check-board">
    <Button aria-pressed={urgent} onClick={()=>sort(!urgent)}>{urgent?"恢复原序":"先办急件"}</Button>
    <small>{failed?"本机无法保存，关闭将丢失进度":"进度保留在本机，修改行程后重新核对"}</small>
    <p role="status">已核对 {done.length} 组 · 待核对 {tasks.length-done.length} 组 · 包括出发建议</p>
    {!!done.length&&<Button type="link" onClick={()=>finish(done.slice(0,-1))}>撤销核对</Button>}
    <input type="search" aria-label="筛选巡检内容" value={term} onChange={e=>search(e.target.value)} placeholder="按地点或核查内容筛选"/>
    {!visible.length&&<p role="status">{term?"无匹配，请更换关键词":"本次核对已结束"}</p>}
    <Button disabled={!visible.length} onClick={()=>downloadText("出发巡检.txt",
      visible.map(t=>t.name+"\n"+t.steps.map(step=>"□ "+step).join("\n")).join("\n\n"))}>导出当前待办</Button>
    <Button aria-pressed={single} onClick={()=>focus(!single)}>{single?"显示各组":"专注一组"}</Button>
    <Button disabled={!visible.length} aria-expanded={brief} onClick={()=>show(!brief)}>{brief?"收起要求":"生成改稿要求"}</Button>
    {brief&&!!visible.length&&<>
      <Button aria-pressed={schedule} onClick={()=>attach(!schedule)}>{schedule?"移除原日程":"附上原日程"}</Button>
      <Button aria-pressed={compact} onClick={()=>hide(!compact)}>{compact?"恢复问题详情":"仅保留问题标题"}</Button>
      <small>活动、地点及待办可能包含价格或个人信息，发送前请检查。</small>
      <textarea aria-label="改稿要求" readOnly rows={5}
      autoFocus onFocus={event=>event.currentTarget.select()} value={draft}/>
      {replan&&<Button type="primary" onClick={()=>replan(draft)}>带到新规划</Button>}
    </>}
    {(single?visible.slice(0,1):visible).map(t=><details key={t.name}>
      <summary>{t.name}</summary>
      <ol>{t.steps.map((line,i)=><li key={i}>{line}</li>)}</ol>
      <Button onClick={()=>finish([...done,t.name])}>这组已核对</Button>
      {visible.length>1&&<Button type="link" onClick={()=>defer([...later.filter(x=>x!==t.name),t.name])}>稍后核对</Button>}
    </details>)}
  </div>;
}
