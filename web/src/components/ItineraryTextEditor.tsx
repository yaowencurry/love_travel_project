import { useState } from "react";
import { Button, Input } from "antd";
import { ReusePacking } from "./ReusePacking";
import { PackingTemplate } from "./PackingTemplate";

/** 保存交由归档版本校验；父组件用版本号作为 key，失败时保留本地草稿。 */
export function ItineraryTextEditor({summary, label, button, value, multiline, busy, save, draftAction, appendFile, packingPlan}: {
  packingPlan?: string;
  summary: string; label: string; button: string; value: string; multiline?: boolean;
  busy: boolean; save: (value: string) => Promise<void>;
  draftAction?: { label: string; transform: (value: string) => string };
  appendFile?: (draft: string, text: string) => string;
}) {
  const [draft, setDraft] = useState(value);
  const [reading, setReading] = useState(false);
  const [fileError, setFileError] = useState("");
  const [uncheckedOnly, setUncheckedOnly] = useState(false);
  // 撤回一次文件合并时恢复导入前的手填内容，不影响已保存的清单。
  const [imported,setImported] = useState<{before:string;after:string}>();
  // 文件只在浏览器内读取。读取期间锁住草稿，避免异步结果覆盖刚输入的物品。
  async function importText(file: File) {
    if (!appendFile) return;
    setReading(true);
    setFileError("");
    try {
      if (file.size > 65536 || !/\.(txt|md)$/i.test(file.name)) {
        throw new Error("请选择不超过 64 KB 的 .txt 或 .md 文件。");
      }
      const text = new TextDecoder("utf-8", {fatal:true}).decode(await file.arrayBuffer());
      // 仅选明确的未完成任务，跳过标题、普通正文和已完成项。后续去重及长度限制复用原逻辑。
      const selected = uncheckedOnly ? text.split(/\r\n?|\n/).filter(line =>
        /^\s*(?:(?:[-*+•]|\d+[.)、])\s+)?(?:\[ \]|☐)\s+\S/.test(line)).join("\n") : text;
      const after = appendFile(draft, selected);
      setImported({before:draft,after});
      setDraft(after);
    } catch (error) {
      setFileError(error instanceof Error && error.name === "Error" ? error.message : "请使用 UTF-8 编码的文本文件。");
    } finally {
      setReading(false);
    }
  }
  // 可选操作只生成候选文本，用户点击后才替换草稿，仍须主动保存。
  const suggestion = draftAction?.transform(draft);
  return <details><summary>{summary}</summary>
    {multiline
      ? <Input.TextArea disabled={reading} aria-label={label} placeholder={label} rows={4} value={draft} onChange={e=>{setDraft(e.target.value);setFileError("");}}/>
      : <Input aria-label={label} maxLength={120} value={draft} onChange={e=>setDraft(e.target.value)}/>}
    {appendFile && <div className="meta-line">
      <div><label><input type="checkbox" checked={uncheckedOnly} disabled={busy || reading}
        onChange={event=>setUncheckedOnly(event.target.checked)}/>只追加未勾选项（[ ] 或 ☐）</label></div>
      <label>追加清单文件（TXT / Markdown，每行一件）
      <input type="file" style={{maxWidth:"100%"}} disabled={busy || reading} accept=".txt,.md"
        onChange={event => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file) void importText(file);
        }}/>
    </label>{fileError && <div role="alert">{fileError}</div>}</div>}
    {imported && draft === imported.after && <Button disabled={busy || reading} onClick={()=>{
      setDraft(imported.before);
      setImported(undefined);
      setFileError("");
    }}>撤销文件追加</Button>}
    {packingPlan && <>
      <PackingTemplate draft={draft} disabled={busy || reading} append={setDraft}/>
      <ReusePacking current={packingPlan} draft={draft} disabled={busy || reading} append={setDraft}/>
    </>}
    {draftAction && suggestion !== undefined && suggestion !== draft &&
      <Button disabled={busy || reading} onClick={() => setDraft(suggestion)}>{draftAction.label}</Button>}
    <Button loading={busy} disabled={reading || draft===value || (!multiline && !draft.trim())}
      onClick={()=>void save(draft)}>{button}</Button>
  </details>;
}
