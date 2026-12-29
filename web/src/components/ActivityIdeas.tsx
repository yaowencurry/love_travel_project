import { useState } from "react";
import { Button } from "antd";

/** 仅收藏文字，不携带原时段的坐标、时间或笔记。跨时段采用时仍需预览和明确保存。 */
export function ActivityIdeas({plan, text, busy, preview}: {
  plan:string; text:string; busy:boolean; preview:(value:string) => void;
}) {
  const storage = `travel:ideas:${plan}`;
  const [ideas, setIdeas] = useState<string[] | null>(() => {
    try {
      const stored: unknown = JSON.parse(localStorage.getItem(storage) ?? "[]");
      return Array.isArray(stored) && stored.every(item => typeof item === "string") ? stored : null;
    } catch {
      return null;
    }
  });
  const [failed, setFailed] = useState(false);
  const [removed,setRemoved] = useState<string[]>();
  const [query,setQuery] = useState("");
  // 保存成功后才更新撤销记录。筛选只影响显示，不改变原顺序和移除目标。
  function save(next: string[], undo?:string[]) {
    try {
      if (next.length) localStorage.setItem(storage, JSON.stringify(next));
      else localStorage.removeItem(storage);
      setIdeas(next);
      setRemoved(undo);
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }
  if (!ideas) return <div role="status">无法读取本机备选活动，请检查浏览器存储。</div>;
  const value = text.trim();
  return <details>
    <summary>本机备选活动 · {ideas.length}</summary>
    <p className="meta-line">只收藏时段文字。本行程各时段都能使用，不随行程导出。</p>
    <Button size="small" disabled={busy || !value || value.length > 4000 || ideas.includes(value)}
      onClick={() => save([value, ...ideas])}>收藏当前安排</Button>
    {failed && <div role="alert">保存失败，请检查浏览器存储空间。</div>}
    {removed && <Button size="small" disabled={busy} onClick={()=>save(removed)}>撤销移出</Button>}
    {(ideas.length>1 || query) && <input aria-label="筛选备选活动" type="search" placeholder="筛选备选活动"
      value={query} onChange={event=>setQuery(event.target.value)}/>}
    {query && !ideas.some(idea=>idea.includes(query.trim())) && <div role="status">没有匹配的备选活动</div>}
    <div style={{maxHeight:220, overflowY:"auto"}}>
      {ideas.map((idea, index) => idea.includes(query.trim()) && <div key={idea}>
        <div style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{idea}</div>
        <Button size="small" type="link" disabled={busy || idea === value} onClick={() => preview(idea)}>预览备选</Button>
        {/* 按整行判断重复，避免短名称碰巧是原文子串。复用建议预览，不直接覆盖草稿。 */}
        <Button size="small" type="link" disabled={busy || !value || value.length+idea.length+1>4000 || `\n${value}\n`.includes(`\n${idea}\n`)}
          onClick={()=>preview(`${value}\n${idea}`)}>预览追加</Button>
        <Button size="small" type="link" disabled={busy} onClick={() => save(ideas.filter((_, position) => position !== index),ideas)}>移出备选</Button>
      </div>)}
    </div>
  </details>;
}
