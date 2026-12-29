import { toolHint } from "../selectors/tripArtifacts";
import { List } from "antd";
import type { AgentEvent } from "../types";

interface SourcePreview {
  title: string;
  url: string;
  excerpt?: string | null;
}

// 这里只列本次会话检索到的资料。推荐实际引用的笔记在对应打卡点展示。
export function researchSources(events: AgentEvent[]) {
  const sources = new Map<string, SourcePreview>();
  let noteStatus = "";
  for (const event of events) {
    if (event.event !== "agent.tool") continue;
    const data = event.data;
    if (data.tool.startsWith("xhs_") || data.tool==="agent_reach_search") noteStatus = toolHint(data);
    const references = (data.references ?? []).map((ref) => ({
      title: ref.title, url: ref.url, excerpt: ref.summary
    }));
    for (const source of [...references, ...(data.notes ?? [])]) {
      // 历史占位摘要没有地址，同一原文在多个阶段可能重复返回。
      if (/^https?:\/\//i.test(source.url)) sources.set(source.url, source);
    }
  }
  return { sources: [...sources.values()], noteStatus };
}

export function ResearchSources({ events }: { events: AgentEvent[] }) {
  const { sources, noteStatus } = researchSources(events);
  return (
    <>
      {noteStatus && <p>{noteStatus}</p>}
      <List dataSource={sources} locale={{ emptyText: "暂无可打开的来源" }} renderItem={(source) => (
        <List.Item key={source.url}>
          <div>
            <a href={source.url} target="_blank" rel="noreferrer">{source.title}</a>
            {source.excerpt && <div className="meta-line">{source.excerpt}</div>}
          </div>
        </List.Item>
      )} />
    </>
  );
}
