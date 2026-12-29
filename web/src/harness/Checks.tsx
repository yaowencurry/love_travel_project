import {useState} from "react";
import {buildDraft,type Intervention} from "./draft";
import "./checks.css";

/** 这些结论只来自服务端规则，随回复归档。折叠状态不隐藏有风险的第一项。 */
export type Check={key:string;title:string;detail:string;level:"corrected"|"notice"|"checked"|"action";intervention?:Intervention|null};
type DraftFn=(text:string)=>void;

/** 原回答不可改动。编辑与预览在消息旁完成，只有显式点击才追加到当前会话草稿。 */
function NextStep({item,onDraft,action}:{item:Check;onDraft:DraftFn;action:Intervention}){
  const [editing,edit]=useState(false);
  const [value,change]=useState(action.initial);
  const [last,save]=useState("");
  const draft=buildDraft(action,value);
  function cancel(){change(action.initial);edit(false);}
  return <li className="harness-action" onKeyDown={e=>{
    if(editing && !e.nativeEvent.isComposing && e.key==="Escape"){e.stopPropagation();cancel();}
  }}>
    <strong>{item.title}</strong><div>{item.detail}</div>
    {!editing ? <div>
      <button type="button" onClick={()=>edit(true)}>编辑下一步</button>
      <span role="status">{last?"已放入草稿 · 打开直接回复查看":""}</span>
    </div> : <div className="step-preview">
      {action.label&&<label>{action.label}<input maxLength={40} value={value} autoFocus
        onChange={e=>change(e.target.value)} inputMode={/^\d+$/.test(action.initial)?"numeric":"text"}/></label>}
      <p>{draft||"请填写有效内容"}</p>
      <button type="button" disabled={!draft||last===draft} onClick={()=>{
        if(draft&&draft!==last){onDraft(draft);save(draft);edit(false);}
      }}>放入草稿</button>
      <button type="button" onClick={cancel}>取消</button>
    </div>}
  </li>;
}

export function Checks({items,onDraft}:{items?:Check[];onDraft?:DraftFn}){
  if(!items?.length)return null;
  const issue=items.find(c=>c.level==="corrected");
  return <details className="harness-details" data-risk={!!issue}>
    <summary>{issue?"已修正 · "+issue.title:"查看本次核对"} <span>{items.length} 项{items.some(i=>i.intervention)?" · 可调整":""}</span></summary>
    <ul>{items.map(c=>c.intervention&&onDraft?
      <NextStep key={c.key} item={c} action={c.intervention} onDraft={onDraft}/>:
      <li key={c.key}><strong>{c.title}</strong><div>{c.detail}</div></li>)}</ul>
  </details>;
}
