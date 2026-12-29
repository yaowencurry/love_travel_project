import { useMemo, useState } from "react";
import { Button, Input } from "antd";
import { evaluate } from "./model";
import { groups } from "./registry";
import { planWrite, searchScenarios, suggestScenarios } from "./selection";
import "./planningLab.css";

/** 按分类、名称、用途和输入字段定位任务，不把输入发给模型。 */
export function PlanningLab({text,change}:{text:string;change:(text:string)=>void}) {
  const [query,setQuery]=useState("");
  const [section,setSection]=useState("");
  const [title,select]=useState("");
  const [drafts,setDrafts]=useState<Map<string,string[]>>(()=>new Map());
  // 保留上次写入的完整文本和任务归属，撤回也一并恢复归属。
  const [written,track]=useState(()=>new Map<string,string>());
  const [undo,remember]=useState<{before:string;after:string;written:Map<string,string>}>();
  const matches=useMemo(()=>searchScenarios(groups,section,query),[section,query]);
  const suggestions=useMemo(()=>suggestScenarios(groups,text),[text]);
  const tool=matches.find(t=>t.title===title)??matches[0];
  const values=tool?(drafts.get(tool.title)??tool.labels.map(()=>"")):[];
  const complete=values.every(v=>v.trim());
  const preview=tool && complete?evaluate(tool,values):undefined;
  const line=tool&&preview?.result?"【"+tool.title+" · 本地推演】"+preview.result:"";
  const {added,update,after}=planWrite(text,line,tool&&written.get(tool.title));

  function save(next:string[]){
    if(tool)setDrafts(prev=>new Map(prev).set(tool.title,next));
  }
  return <details className="planning-lab">
    <summary>出行推演</summary>
    <p>用自己的数据算一算。结果只在本页预览，写入草稿后仍可修改。</p>
    <div className="lab-picker">
      <Input allowClear aria-label="搜索推演" placeholder="搜任务，如景点、时间" value={query}
        onChange={e=>{setQuery(e.target.value);setSection("");select("");}}/>
      <select aria-label="推演分类" value={section} onChange={e=>{setSection(e.target.value);setQuery("");select("");}}>
        <option value="">全部分类</option>
        {groups.map(g=><option key={g.label}>{g.label}</option>)}
      </select>
      {tool?<select aria-label="选择推演任务" value={tool.title} onChange={e=>select(e.target.value)}>
        {matches.map(t=><option key={t.title}>{t.title}</option>)}
      </select>:<span role="status">没有匹配的推演，换个关键词试试</span>}
    </div>
    {!query&&!section&&suggestions.length>0&&<div className="lab-buttons lab-suggest">
      按草稿推荐
      {suggestions.map(name=><Button key={name} size="small" type="text"
        onClick={()=>select(name)} aria-pressed={tool?.title===name}>{name}</Button>)}
    </div>}
    {tool&&<div className="lab-work" key={tool.title}>
      <p>{tool.goal}</p>
      <div className="lab-buttons">
        <Button type="text" size="small" disabled={values.some(v=>v.trim())} onClick={()=>save(tool.examples)}>试用示例</Button>
        <Button type="text" size="small" disabled={!values.some(Boolean)} onClick={()=>save(tool.labels.map(()=>""))}>清空本项</Button>
      </div>
      {tool.labels.map((label,i)=><label key={label}>
        {label}
        <Input.TextArea aria-label={label} value={values[i]} maxLength={3000}
          placeholder={tool.examples[i]} autoSize={{minRows:tool.examples[i].includes("\n")?2:1,maxRows:5}}
          onChange={e=>save(values.map((v,j)=>j===i?e.target.value:v))}/>
      </label>)}
      <output aria-live="polite" className={preview?.issue?"lab-alert":""}>
        {preview?.issue||preview?.result||"填好后显示推演结果"}
      </output>
      <div className="lab-buttons">
        <Button disabled={!line||added} onClick={()=>{
          track(new Map(written).set(tool.title,line));
          remember({before:text,after,written});
          change(after);
        }}>{added?"已写入草稿":update&&line?"更新草稿":"写入草稿"}</Button>
        {undo?.after===text&&<Button type="text" onClick={()=>{change(undo.before);track(undo.written);remember(undefined);}}>撤回写入</Button>}
      </div>
    </div>}
  </details>;
}
