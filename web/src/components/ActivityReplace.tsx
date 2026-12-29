import { useState } from "react";
import { Button, Input } from "antd";

/** 只替换当前时段的文字，不对地点、引用或其他日程执行批量修改。 */
export function ActivityReplace({text, busy, apply}: {text:string; busy:boolean; apply:(value:string) => void}) {
  const [query, setQuery] = useState("");
  const [replacement, setReplacement] = useState("");
  // 只允许撤销刚应用的文字。后续手工编辑后不提供会覆盖新内容的操作。
  const [undo,setUndo] = useState<{before:string;after:string}>();
  // 按字面量拆分再拼回。这样站名中的圆点和替换值中的 $& 都不会作为特殊符号解释。
  const parts = query ? text.split(query) : [text];
  const count = parts.length - 1;
  const next = parts.join(replacement);
  // 保留其余匹配处的原文，首处和全部替换共用撤销记录。
  const first = parts[0] + replacement + parts.slice(1).join(query);
  function replace(value:string) {
    setUndo({before:text,after:value});
    apply(value);
    setQuery("");
    setReplacement("");
  }
  return <details>
    <summary>查找替换当前安排</summary>
    {undo && undo.after === text && <Button size="small" disabled={busy} onClick={()=>{
      apply(undo.before);
      setUndo(undefined);
    }}>撤销本次替换</Button>}
    <Input aria-label="查找文字" placeholder="查找文字，例如东门" maxLength={80}
      value={query} onChange={event => setQuery(event.target.value)}/>
    <Input aria-label="替换为" placeholder="替换为，留空表示删除" maxLength={80}
      value={replacement} onChange={event => setReplacement(event.target.value)}/>
    {query && !count && <span role="status">未找到相同文字。</span>}
    {!!count && <>
      <div className="meta-line">预览 · 地图地点保持不变，替换后请重新核对离开时间。</div>
      <p style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{parts.map((part,index) =>
        <span key={index}>{index > 0 && (replacement ? <mark>{replacement}</mark> : <del>{query}</del>)}{part}</span>)}</p>
      {count > 1 && <Button size="small" disabled={busy || first === text || !first.trim()}
        onClick={()=>replace(first)}>仅替换首处</Button>}
      <Button size="small" disabled={busy || !next.trim() || next === text}
        onClick={() => replace(next)}>替换 {count} 处</Button>
    </>}
  </details>;
}
