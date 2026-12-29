import {useState} from "react";
import {buildDraft,type Intervention} from "./draft";
import {checkSummary} from "./summary";
import "./checks.css";

/** 这些结论只来自服务端规则，随回复归档。折叠状态不隐藏有风险的第一项。 */
export type Check={key:string;title:string;detail:string;level:"corrected"|"notice"|"checked"|"action";intervention?:Intervention|null};
type DraftFn=(text:string)=>void;

/** 原回答不可改动。编辑与预览在消息旁完成，只有显式点击才追加到当前会话草稿。 */
function NextStep({onDraft,action}:{onDraft:DraftFn;action:Intervention}){
  const [editing,edit]=useState(false);
  const [value,change]=useState(action.initial);
  const [last,save]=useState("");
  const draft=buildDraft(action,value);
  function cancel(){change(action.initial);edit(false);}
  return <div className="harness-action" onKeyDown={e=>{
    if(editing && !e.nativeEvent.isComposing && e.key==="Escape"){e.stopPropagation();cancel();}
  }}>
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
  </div>;
}

export function Checks({items,onDraft}:{items?:Check[];onDraft?:DraftFn}){
  if(!items?.length)return null;
  const summary=checkSummary(items,!!onDraft);
  return <details className="harness-details" data-risk={summary.corrected}>
    <summary><span>{summary.text}</span></summary>
    {/* 单条标题已在折叠入口中展示。多条保留每项标题及其对应的解释和操作。 */}
    <ul>{items.map(item=><li key={item.key}>
      {items.length>1 && <strong>{item.title}</strong>}
      <div>{item.detail}</div>
      {item.intervention && onDraft && <NextStep action={item.intervention} onDraft={onDraft}/>}
    </li>)}</ul>
  </details>;
}
