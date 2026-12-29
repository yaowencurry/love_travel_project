import { useRef, useState } from "react";
import type { ComponentRef } from "react";
import { DiaryInspire, DiarySearch, TravelMission } from "./DiaryTools";
import { DiaryMemories } from "./DiaryMemories";
import { Button, Input } from "antd";
import { downloadText } from "../downloadText";
import type { AgentSession } from "../types";

/** 按日重建文件控件。读完的预览由父级按天暂存，切换日期后不会串到另一天。 */
function DiaryImport({text,update,draft,setDraft}:{text:string;update:(value:string)=>void;draft:string;setDraft:(value:string)=>void}) {
  const [error,setError] = useState("");
  const [busy,setBusy] = useState(false);
  async function load(file:File) {
    // 仅在新文件完整通过校验后替换上一段预览。
    setError("");setBusy(true);
    try {
      if (file.size>16384 || !/\.txt$/i.test(file.name)) return setError("请选择 16 KB 以内的 TXT 文件。");
      const value = new TextDecoder("utf-8",{fatal:true}).decode(await file.arrayBuffer()).replace(/\r\n?/g,"\n").trim();
      if (!value || value.includes("\0")) return setError("请选择含日记正文的文本文件。");
      setDraft(value);
    } catch {
      setError("请使用 UTF-8 编码的文本文件。");
    } finally { setBusy(false); }
  }
  const combined = [text,draft].filter(Boolean).join("\n");
  return <div>
    <label>追加本地日记文本（TXT）<input type="file" accept=".txt" style={{maxWidth:"100%"}} disabled={busy} onChange={event=>{
      const file = event.target.files?.[0];event.target.value="";
      if (file) void load(file);
    }}/></label>
    {error && <div role="alert">{error}</div>}
    {draft && <><Input.TextArea aria-label="编辑待追加片段" rows={4} disabled={busy} value={draft}
      onChange={event=>setDraft(event.target.value)}/>
      {combined.length>4000 && <div>追加后超过 4000 字，请精简内容。</div>}
      <Button size="small" disabled={busy || !draft.trim() || combined.length>4000} onClick={()=>{update(combined);setDraft("");}}>追加到当天</Button>
      <Button type="link" size="small" disabled={busy} onClick={()=>setDraft("")}>取消追加</Button></>}
  </div>;
}

/** 由父组件以行程编号为 key 挂载。按天分开保存，避免改一天的感想覆盖整趟日记。 */
export function TravelDiary({session}: {session: AgentSession}) {
  const days = session.snapshots.at(-1)?.itinerary ?? [];
  const storage = (day:number) => `travel:diary:${session.id}:${day}`;
  const [selected, setSelected] = useState(days[0]?.day);
  const editor = useRef<ComponentRef<typeof Input.TextArea>>(null);
  // 未确认的导入片段只留在内存，既不落盘也不混入下载文件。
  const [previews,setPreviews] = useState(new Map<number,string>());
  const [notes, setNotes] = useState(() => {
    try {
      return new Map(days.map(({day}) => [day, localStorage.getItem(storage(day)) ?? ""]));
    } catch {
      return null;
    }
  });
  const [unsaved, setUnsaved] = useState(new Set<number>());
  // 只在本次打开期间保留每一天最后清空的文字，关闭页面后不留下删除副本。
  const [cleared, setCleared] = useState(new Map<number,string>());
  // 每天只保留最后一次追加前的正文。手改正文后立即失效，切换日期互不影响。
  const [beforeAppend,setBeforeAppend] = useState(new Map<number,string>());
  if (!days.length) return null;
  if (!notes) return <div role="status">无法读取本机日记，请检查浏览器存储权限。</div>;
  const active = days.some(item => item.day === selected) ? selected : days[0].day;
  // 只导出用户自己的记录。日号取自行程顺序，避免把预订、地点或模型生成内容混进日记。
  const content = days.flatMap(({day}) => {
    const text = notes.get(day)?.trim();
    return text ? [`第 ${day} 天\n${text}`] : [];
  }).join("\n\n");
  function update(text:string, append=false) {
    if (!notes) return;
    const previous = notes.get(active) ?? "";
    const undo = new Map(beforeAppend);
    if (append) undo.set(active,previous);
    else if (text !== previous) undo.delete(active);
    setBeforeAppend(undo);
    const history = new Map(cleared);
    if (text.trim()) history.delete(active);
    else if (previous.trim()) history.set(active, previous);
    setCleared(history);
    setNotes(new Map(notes).set(active, text));
    // 输入与撤销共用存储路径。写入失败仍保留可下载的内容并标注未保存的日期。
    const pending = new Set(unsaved);
    try {
      if (text.trim()) localStorage.setItem(storage(active), text);
      else localStorage.removeItem(storage(active));
      pending.delete(active);
    } catch {
      pending.add(active);
    }
    setUnsaved(pending);
  }
  return <details>
    <summary>本机旅行日记</summary>
    <div className="meta-line">按行程日号自动保存在此浏览器。清空当天文字即删除，不随行程分享。</div>
    <DiarySearch notes={notes} select={setSelected}/>
    <label>日记对应日期 <select value={active} onChange={event => setSelected(Number(event.target.value))}>
      {days.map(({day}) => <option key={day} value={day}>第 {day} 天{unsaved.has(day) ? "（未保存）" : ""}</option>)}
    </select></label>
    <TravelMission key={`mission-${active}`} storageKey={`travel:mission:${session.id}:${active}`}/>
    <DiaryInspire key={`prompt-${active}`} text={notes.get(active) ?? ""} append={value=>{
      update(value,true);
      // 等受控文本框更新后再移动光标，用户可直接在问题下一行输入。
      requestAnimationFrame(()=>editor.current?.focus({cursor:"end"}));
    }}/>
    <Input.TextArea ref={editor} aria-label="当天感想" placeholder="今天最想记住的事…" rows={4} maxLength={4000}
      value={notes.get(active) ?? ""} onChange={event => update(event.target.value)}/>
    {/* 浏览器会截断超长粘贴，达到上限时明确提醒核对尾部。 */}
    <div className="meta-line" role="status">{notes.get(active)?.length === 4000
      ? "已达 4000 字上限，请核对末尾是否完整。" : `${notes.get(active)?.length ?? 0} / 4000`}</div>
    {cleared.has(active) && <Button size="small" onClick={() => update(cleared.get(active) ?? "")}>撤销清空当天日记</Button>}
    {unsaved.size > 0 && <div role="alert">部分日期未能保存，请在离开前下载日记。</div>}
    {unsaved.has(active) && <Button size="small" onClick={()=>update(notes.get(active) ?? "")}>重试保存当天</Button>}
    <DiaryImport key={active} text={notes.get(active) ?? ""} update={value=>update(value,true)} draft={previews.get(active) ?? ""}
      setDraft={value=>setPreviews(previous=>new Map(previous).set(active,value))}/>
    {beforeAppend.has(active) && <Button size="small" onClick={()=>update(beforeAppend.get(active) ?? "")}>撤回日记追加</Button>}
    {/* 单日下载只读已确认的当日正文，不附带预览或其他日期。 */}
    <Button size="small" disabled={!notes.get(active)?.trim()} onClick={() =>
      downloadText(`第${active}天日记.txt`,notes.get(active) ?? "")}>仅下载当天日记</Button>
    <Button size="small" disabled={!content} onClick={() => downloadText("旅行日记.txt", content)}>下载日记</Button>
    <DiaryMemories plan={session.id} notes={notes} day={active} select={setSelected}/>
    <PhotoBook day={active}/>
  </details>;
}
import { PhotoBook } from "./PhotoBook";
