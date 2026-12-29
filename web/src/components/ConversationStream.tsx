import { toolHint } from "../selectors/tripArtifacts";
import { Checks } from "../harness/Checks";
import { Deals } from "../deals/Deals";
import { hotelLinks, hotelEvidenceLink } from "../deals/hotelLinks";
import "../deals/hotelLinks.css";
import { ReplyCopy } from "./ReplyCopy";
import { readableMessage, textLines } from "../selectors/thread";
import { useMemo, useState } from "react";
import { Card, Flex, Space, Tag, Typography, Button } from "antd";
import { CompassOutlined, DownOutlined, EyeOutlined, ToolOutlined, UpOutlined, UserOutlined } from "@ant-design/icons";
import type { AgentEvent, ChatMessage } from "../types";
import { serverRunStatus, thinkingStatus, traceDescription, traceTitle } from "../selectors/agentSelectors";

const { Text, Title, Paragraph } = Typography;

/** 仅渲染这家门店已核实的入口。两个链接放在同一行，避免窄屏换行后误以为属于下一家。 */
function LocationLinks({ item, line }: { item: ChatMessage; line: string }) {
  // 独立的评价来源不依赖高德地点，只对本条回复已核实的门店展示。
  const evidence = hotelEvidenceLink(item.review_links, line);
  const links = evidence ? [evidence] : hotelLinks(item.nearby_hotels, line);
  if (!links.length) return null;
  return <span className="nearby-hotel-links">
    {links.map(link =>
      <a key={link.href} className="nearby-hotel-link" href={link.href} target="_blank"
        rel="noopener noreferrer" aria-label={link.name + "，" + link.label}>{link.label}</a>
    )}
  </span>;
}

export function MessageList({ messages,sessionId,onDraft }: { messages: ChatMessage[];onDraft?:(fact:string)=>void;sessionId?:string }) {
  if (!messages.length) {
    return (
      <div className="empty-state">
        <Title level={2}>想去哪里走走？</Title>

      </div>
    );
  }
  return (
    <div className="message-list" role="log" aria-label="旅行对话" aria-live="polite" aria-relevant="additions">
      {messages.map((item) => (
        <div key={item.id} className={`message-row ${item.role}`}>
          <div className="message-avatar" aria-hidden="true">
            {item.role === "user" ? <UserOutlined /> : <CompassOutlined />}
          </div>
          <div className="message-bubble">
            <Paragraph aria-label={item.role==="user"?"你":"旅行助手"}>
              {item.role==="user"?readableMessage(item):textLines(readableMessage(item)).map(({heading,parts},i)=>
                <span key={i} className={heading?"reply-heading":"reply-line"}>
                  {parts.map(({text,bold},j)=>bold?<strong key={j}>{text.slice(2,-2)}</strong>:text||null)}
                  <LocationLinks item={item} line={parts[0]?.text ?? ""}/>
                </span>)}
            </Paragraph>
            {item.role === "assistant" && <Checks items={item.checks} onDraft={onDraft}/>}
            {item.role === "assistant" && item.results && <Deals onDraft={onDraft} initial={item.results} sessionId={sessionId}/>}
            {item.role === "assistant" && item.content.trim() && <ReplyCopy text={item.content}/>}
          </div>
        </div>
      ))}
    </div>
  );
}

export function WorkTraceBlock({ events, latestThinkingEvent, onOpenArtifacts }: { events: AgentEvent[]; latestThinkingEvent?: AgentEvent; onOpenArtifacts: () => void }) {
  const [inlineOpen, setInlineOpen] = useState(false);
  const latest = latestThinkingEvent ?? events.at(-1);
  const status = serverRunStatus(latest);
  const thinking = thinkingStatus(latest);
  const timeline = useMemo(() => compactTraceEvents(events), [events]);
  const newestTimeline = useMemo(() => [...timeline].reverse(), [timeline]);
  const collapsedPreview = newestTimeline.slice(0, 2);

  function toggleInlinePanel() {
    setInlineOpen((current) => !current);
  }

  if (!events.length) {
    return null;
  }

  return (
    <Card className={`work-trace-block thinking-card ${status.key}`} size="small">
      <Flex className="thinking-card-header" align="center" justify="space-between">
        <Space className="thinking-card-title">
          <ToolOutlined />
          <Text>最近思考：{latest ? traceTitle(latest) : "工作轨迹"}</Text>
        </Space>
        <Space className="thinking-card-actions">
          <Tag className={`server-status-tag ${thinking.key}`} aria-label="服务端运行状态">
            {thinking.label}
          </Tag>
          <Button className="trace-link" type="link" size="small" icon={inlineOpen ? <UpOutlined /> : <DownOutlined />} onClick={toggleInlinePanel}>
            {inlineOpen ? "收起" : "展开"}
          </Button>
          <Button className="trace-link" type="link" size="small" icon={<EyeOutlined />} onClick={onOpenArtifacts}>
            查看全部
          </Button>
        </Space>
      </Flex>
      <div className="trace-summary">{latest ? traceDescription(latest) : "暂无过程产物。"}</div>
      <div className={`thinking-inline-motion ${inlineOpen ? "expanded" : "collapsed"}`}>
        {inlineOpen ? (
          <div className="thinking-inline-panel" aria-label="模型公开思考过程">
            {newestTimeline.map((event, index) => (
              <ThinkingProcessCard key={`${event.event}-${event.created_at}-${index}`} event={event} repeatCount={event.count} density="inline" />
            ))}
          </div>
        ) : collapsedPreview.length ? (
          <div className="thinking-inline-collapsed" aria-label="最近两条公开思考">
            {collapsedPreview.map((event, index) => (
              <ThinkingProcessCard key={`${event.event}-${event.created_at}-collapsed-${index}`} event={event} repeatCount={event.count} density="compact" />
            ))}
          </div>
        ) : null}
      </div>
    </Card>
  );
}

type CompactTraceEvent = AgentEvent & { count: number };

export function ThinkingProcessCard({ event, repeatCount = 1, density = "default" }: { event: AgentEvent; repeatCount?: number; density?: "default" | "inline" | "compact" }) {
  const [detailsOpen, setDetailsOpen] = useState(false);
  const status = thinkingStatus(event);
  const evidence = traceEvidence(event);
  const toolDetails = toolIOSections(event);
  const canShowDetails = density !== "compact" && toolDetails.length > 0;
  return (
    <article className={`thinking-process-card ${status.key} ${density}`}>
      <div className="thinking-process-head">
        <span className="thinking-process-dot" />
        <Text strong>{traceTitle(event)}</Text>
        <Tag className={`server-status-tag ${status.key}`}>{status.label}</Tag>
        {repeatCount > 1 ? <Tag className="thinking-repeat-tag">x{repeatCount}</Tag> : null}
      </div>
      <Text className="thinking-process-summary">{traceDescription(event)}</Text>
      {evidence ? <Text className="thinking-process-evidence">{evidence}</Text> : null}
      {canShowDetails ? (
        <div className="thinking-tool-disclosure">
          <Button
            className="thinking-tool-toggle"
            type="link"
            size="small"
            icon={detailsOpen ? <UpOutlined /> : <DownOutlined />}
            onClick={() => setDetailsOpen((current) => !current)}
          >
            {detailsOpen ? "收起输入输出" : "查看输入输出"}
          </Button>
          {detailsOpen ? (
            <div className="thinking-tool-io" aria-label="工具输入输出摘要">
              {toolDetails.map((detail) => (
                <section key={detail.label} className="thinking-tool-io-section">
                  <Text className="thinking-tool-io-label">{detail.label}</Text>
                  <Text className="thinking-tool-io-value">{detail.value}</Text>
                </section>
              ))}
            </div>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}

function compactTraceEvents(events: AgentEvent[]): CompactTraceEvent[] {
  return events.reduce<CompactTraceEvent[]>((items, event) => {
    const previous = items.at(-1);
    if (previous && traceTitle(previous) === traceTitle(event) && traceDescription(previous) === traceDescription(event)) {
      previous.count += 1;
      return items;
    }
    items.push({ ...event, count: 1 });
    return items;
  }, []);
}

export function traceEvidence(event: AgentEvent) {
  if (event.event === "agent.thinking" && Array.isArray(event.data.evidence) && event.data.evidence.length) {
    return event.data.evidence.slice(0, 2).join(" / ");
  }
  if (event.event === "agent.tool") {
    return toolHint(event.data) || "";
  }
  if (event.event === "agent.rationale") {
    return event.data.risk || "";
  }
  return "";
}

function toolIOSections(event: AgentEvent) {
  if (event.event !== "agent.tool") {
    return [];
  }
  const sections = [
    { label: "工具", value: event.data.tool },
    event.data.skill ? { label: "Skill", value: event.data.skill } : null,
    { label: "输入", value: event.data.input_summary || "未提供输入摘要" },
    { label: "输出", value: toolHint(event.data) || "未提供输出摘要" },
  ].filter(Boolean) as Array<{ label: string; value: string }>;
  const extra = toolExtraSummary(event);
  return extra ? [...sections, { label: "附加结果", value: extra }] : sections;
}

function toolExtraSummary(event: AgentEvent) {
  if (event.event !== "agent.tool") {
    return "";
  }
  const parts: string[] = [];
  if (Array.isArray(event.data.references) && event.data.references.length) {
    parts.push(`参考资料 ${event.data.references.length} 条`);
  }
  if (Array.isArray(event.data.photo_spots) && event.data.photo_spots.length) {
    parts.push(`打卡点 ${event.data.photo_spots.length} 个`);
  }
  if (event.data.destination_context) {
    parts.push(`目的地上下文：${event.data.destination_context.poi_name}`);
  }
  if (event.data.domain_knowledge) {
    parts.push(`知识包：${event.data.domain_knowledge.poi_name}`);
  }
  if (event.data.plan_evaluation) {
    parts.push(`预算状态：${event.data.plan_evaluation.budget_status}`);
  }
  return parts.join(" / ");
}
