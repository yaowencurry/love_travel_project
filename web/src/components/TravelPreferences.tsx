import { useEffect, useState } from "react";
import { Button } from "antd";

const storageKey = "travel:common-preferences";

/** 从当前输入按行选择，避免保存整段旅行计划。偏好仅在用户主动点击时加入原有输入框。 */
export function TravelPreferences({text, change}: {text:string; change:(value:string) => void}) {
  function readSaved() {
    try {
      const values: unknown = JSON.parse(localStorage.getItem(storageKey) ?? "[]");
      return Array.isArray(values) && values.every(value => typeof value === "string") ? values : null;
    } catch {
      return null;
    }
  }
  const [saved, setSaved] = useState<string[] | null>(readSaved);
  const [removed,setRemoved] = useState<string[]>();
  const [addition,setAddition] = useState<{before:string;after:string}>();
  // 撤回只适用于刚加入后的整段内容，后续手改不能被旧草稿覆盖。
  useEffect(() => {
    if (addition && addition.after !== text) setAddition(undefined);
  }, [text,addition]);
  useEffect(() => {
    // 其他标签新增或移除偏好时及时刷新，避免用页面打开时的旧列表覆盖新值。
    function sync(event: StorageEvent) {
      if (event.key === storageKey || event.key === null) {
        const next = readSaved();
        setSaved(next);
        setRemoved(undefined);
        // 另一标签移除当前行后退出编辑，避免不存在的行锁定其他操作。
        setEditing(current => next?.includes(current) ? current : "");
      }
    }
    window.addEventListener("storage",sync);
    return () => window.removeEventListener("storage",sync);
  }, []);
  const [choice, setChoice] = useState("");
  const [editing,setEditing] = useState("");
  const [draft,setDraft] = useState("");
  const [failed, setFailed] = useState(false);
  if (!saved) return <span className="meta-line">本机偏好暂不可用</span>;
  const lines = new Set(text.split("\n").map(line => line.trim()).filter(Boolean));
  const options = [...lines].filter(line => !saved.includes(line));
  const selected = options.includes(choice) ? choice : "";
  function store(next:string[], undo?:string[]) {
    try {
      if (next.length) localStorage.setItem(storageKey, JSON.stringify(next));
      else localStorage.removeItem(storageKey);
      setSaved(next);
      setRemoved(undo);
      setFailed(false);
      setChoice("");
      setEditing("");
    } catch {
      setFailed(true);
    }
  }
  return <details style={{gridColumn:"1 / -1",minWidth:0}}>
    <summary>常用旅行偏好</summary>
    <div className="meta-line">在旅行要求中单独写一行偏好，再选择保存。仅在本机保留，不会自动发送。</div>
    {!editing && options.length > 0 && <>
      <select style={{maxWidth:"100%"}} aria-label="选择要保存的偏好" value={selected} onChange={event => setChoice(event.target.value)}>
        <option value="">选择要保存的偏好</option>
        {options.map(line => <option key={line} value={line}>{line}</option>)}
      </select>
      <Button size="small" disabled={!selected} onClick={() => store([...saved,selected])}>保存这行偏好</Button>
    </>}
    {saved.map(line => <div key={line} style={{overflowWrap:"anywhere"}}>
      {/* 修改只更新本机对应行，保持已有输入、顺序及其他偏好不变。存储失败时保留草稿。 */}
      {editing === line ? <>
        <input autoFocus aria-label="修改这行偏好" style={{width:"95%"}} value={draft} onChange={event=>setDraft(event.target.value)}
          onKeyDown={event=>{
            if (event.key==="Escape" && !event.nativeEvent.isComposing) {
              event.stopPropagation();
              setEditing("");
            }
          }}/>
        {draft.trim() !== line && saved.includes(draft.trim()) && <span role="alert">已有相同偏好</span>}
        <Button size="small" disabled={!draft.trim() || saved.includes(draft.trim())}
          onClick={()=>store(saved.map(item=>item===line ? draft.trim() : item))}>更新偏好</Button>
        <Button size="small" type="link" onClick={()=>setEditing("")}>取消修改</Button>
      </> : <>
      {line}
      <Button size="small" type="link" disabled={lines.has(line)}
        onClick={() => {
          const after = text + (text && !text.endsWith("\n") ? "\n" : "") + line;
          setAddition({before:text,after});
          change(after);
        }}>加入要求</Button>
      <Button size="small" type="link" disabled={!!editing} onClick={()=>{setEditing(line);setDraft(line);}}>修改偏好</Button>
      <Button size="small" type="link" disabled={!!editing} onClick={() => store(saved.filter(value => value !== line),saved)}>移除偏好</Button>
      </>}
    </div>)}
    {removed && !editing && <Button size="small" onClick={()=>store(removed)}>撤销移除</Button>}
    {addition?.after === text && <Button size="small" onClick={()=>change(addition.before)}>撤回加入</Button>}
    {failed && <div role="alert">未能更新偏好，请检查浏览器存储。</div>}
  </details>;
}
