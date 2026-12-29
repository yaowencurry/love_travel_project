import type { AgentEvent, AgentSnapshot, XhsNoteExample } from "../types";

// 只把早期草案真正引用过、能逐字匹配已读正文的条目列为核对材料。
// 最终方案已有的笔记在对应日期展示，这里按笔记 ID 去重。
export function PriorNoteSources({snapshots,events}:{snapshots:AgentSnapshot[];events:AgentEvent[]}) {
  const final = snapshots.at(-1);
  const used = new Set(final?.itinerary.flatMap(day=>(day.citations??[]).map(c=>c.note_id)));
  const notes = new Map<string,XhsNoteExample[]>();
  for (const event of events) {
    if (event.event !== "agent.tool" || !["xhs_cli_search","xhs_http_search"].includes(event.data.tool)) continue;
    for (const note of event.data.notes??[]) {
      if (note.note_id && note.excerpt && note.url.startsWith("https://www.xiaohongshu.com/")) {
        notes.set(note.note_id,[note,...(notes.get(note.note_id)??[])]);
      }
    }
  }
  const rows = [];
  for (const snapshot of snapshots.slice(0,-1).reverse()) {
    for (const day of snapshot.itinerary) {
      for (const citation of day.citations??[]) {
        if (used.has(citation.note_id) || !citation.quote.trim()) continue;
        const original=notes.get(citation.note_id)?.find(note=>note.excerpt?.includes(citation.quote));
        if (original) {
          used.add(citation.note_id);
          rows.push(<li key={citation.note_id}>{original.title} · {citation.quote} <a href={original.url}
            target="_blank" rel="noreferrer">查看原文</a></li>);
        }
      }
    }
  }
  return rows.length ? <section aria-label="草案参考笔记"><strong>草案参考笔记</strong>
    <p>以下笔记曾在规划时引用。请核对笔记中的地点和条件是否适用于最终行程。</p><ul>{rows}</ul></section> : null;
}
