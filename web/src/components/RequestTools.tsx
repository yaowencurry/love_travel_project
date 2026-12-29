import { useState } from "react";
import { requestTools, type Tool } from "../selectors/requestTools";

/** 切换工具保留本次输入。只有原文仍与追加后的内容完全一致时才允许撤销。 */
type Draft = {text:string;change:(value:string)=>void};
export function RequestTools(props:Draft) {
  return <ToolPanel tools={requestTools} title="整理旅行要求" draft={props}/>;
}

/** 共用输入与预览。没有绑定草稿时只能清空本项，不会向行程写入试算数据。 */
export function ToolPanel({tools,title,draft,kind=""}:{tools:Tool[];title:string;draft?:Draft;kind?:string}) {
  const {text,change} = draft ?? {text:"",change:undefined};
  const [index,select] = useState(0);
  const [drafts,setDrafts] = useState(()=>tools.map(tool=>tool.fields.map(()=>"")));
  const [undo,remember] = useState<{before:string;after:string}>();
  const tool = tools[index];
  const values = drafts[index];
  const result = tool.preview(values);
  function edit(position:number,value:string) {
    setDrafts(current=>current.map((row,key)=>key===index ? row.map((old,column)=>column===position ? value : old) : row));
  }
  function append() {
    if (!result.text || !change) return;
    const after = [text,result.text].filter(Boolean).join("\n");
    remember({before:text,after});
    change(after);
  }
  return <details className={`request-tools ${kind}`}>
    <summary>{title}</summary>
    <div>
      <select aria-label={draft?"整理方式":title} value={index} onChange={event=>select(+event.target.value)}>
        {tools.map((item,key)=><option key={item.name} value={key}>{item.name}</option>)}
      </select>
      {tool.fields.map((label,position)=><label key={label}>{label}
        {label.includes("每行") ? <textarea rows={3} value={values[position]} onChange={event=>edit(position,event.target.value)}/>
          : <input type={label.endsWith("时间")?"time":"text"} inputMode={label.includes("UTC")?"text":"decimal"} value={values[position]} onChange={event=>edit(position,event.target.value)}/>}
      </label>)}
      <output style={{whiteSpace:"pre-line"}}>{result.issue || result.text}</output>
      {change ? <button type="button" disabled={!result.text || text.split("\n").includes(result.text)} onClick={append}>加入旅行要求</button>
        : <button type="button" onClick={()=>setDrafts(current=>current.map((row,key)=>key===index?row.map(()=>""):row))}>清空本项</button>}
      {change && undo?.after===text && <button type="button" onClick={()=>{change(undo.before);remember(undefined)}}>撤销追加</button>}
    </div>
  </details>;
}
