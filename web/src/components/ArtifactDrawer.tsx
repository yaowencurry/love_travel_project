import { useState } from "react";
import { Usage } from "../coach/Usage";
import { ArtifactList, Bookings, OfferHistory } from "./ArtifactList";
import { artifactItems, currentTools, destinationEvents, type ArtifactKey } from "../selectors/tripArtifacts";
import type { AgentSession, WeatherContext } from "../types";
import "../artifacts.css";
import { WeatherDetails } from "./WeatherDetails";
import { PlanComparison } from "./PlanComparison";
import { Alert, Button, Col, Drawer, List, Space, Statistic, Tabs, Timeline, Typography } from "antd";
import { CopyOutlined } from "@ant-design/icons";
import type { AgentEvent, AgentSnapshot, QuoteOption } from "../types";
import { allQuoteOptions, mealLabel, selectedTotal, thinkingStatus, traceDescription, traceTitle } from "../selectors/agentSelectors";
import { DianpingShops } from "./DianpingShops";
import { ResearchSources } from "./ResearchSources";
import { ThinkingProcessCard } from "./ConversationStream";

const { Text } = Typography;

export function ArtifactDrawer({
  session, open,
  onClose,
  snapshot,
  events,
  onCopy
}: {
  session: AgentSession; open: boolean;
  onClose: () => void;
  snapshot: AgentSnapshot | null;
  events: AgentEvent[];
  onCopy: () => void;
}) {
  // 侧栏从工具事件即时更新，切换会话后不沿用上一份行程的详情和选中项。
  const [detail, select] = useState<ArtifactKey>();
  // 收起动画结束后再还原列表，避免关闭详情时闪出第二份产物列表。
  const [closing, close] = useState(false);
  const own = events.filter(event=>event.session_id===session.id);
  // 轨迹保留全部历史，当前产物只读本次目的地的工具事件。
  const active = destinationEvents(own, session.id);
  const tools = currentTools(active,session.id);
  const items = artifactItems(session,snapshot,tools);
  const list = <><Usage session={session}/><ArtifactList items={items} select={select}/></>;
  const quotes = allQuoteOptions(snapshot);
  const research = (notes:boolean) => active.filter(e=>e.event==="agent.tool" &&
    (notes ? e.data.tool.startsWith("xhs_") : e.data.tool==="agent_reach_search"));
  return <>
    <aside className="artifact-rail" aria-label="行程产物">
      <h2>行程产物</h2>{list}
      <Button type="text" onClick={()=>select("trace")}>查看工作轨迹</Button>
    </aside>
    <Drawer className="artifact-drawer" title={detail?"方案详情":"行程产物"} placement="right"
      width="min(720px,100vw)" open={!closing&&(open||!!detail)} onClose={()=>{close(true);onClose();}}
      afterOpenChange={visible=>{if(!visible){select(undefined);close(false);}}}>
      {!detail ? <>{list}<Button onClick={()=>select("trace")}>查看工作轨迹</Button></> : <>
      {open && <Button type="text" onClick={()=>select(undefined)}>‹ 返回产物列表</Button>}
      <Tabs activeKey={detail} onChange={key=>select(key as ArtifactKey)}
        items={[
          { key: "thinking", label: "思考过程", children: <ThinkingTimeline events={own} /> },
          { key: "itinerary", label: "行程", children: <ItineraryPreview snapshot={snapshot} /> },
          { key: "budget", label: "预算", children: <BudgetPreview snapshot={snapshot} /> },
          { key: "quotes", label: "报价", children: <><OfferHistory session={session}/><QuotePreview quotes={quotes} /></> },
          { key: "meals", label: "餐饮", children: <>
            {tools.dining && <DianpingShops event={tools.dining}/>}
            {(!tools.dining || !!snapshot?.meal_recommendations.length) && <MealPreview snapshot={snapshot} />}
          </> },
          { key: "photos", label: "打卡", children: <PhotoSpotPreview snapshot={snapshot} /> },
          { key: "sources", label: "联网攻略", children: <ResearchSources events={research(false)} /> },
          { key: "notes", label: "小红书", children: <ResearchSources events={research(true)} /> },
          { key: "bookings", label:"订单与预订", children:<Bookings session={session} snapshot={snapshot}/> },
          { key: "context", label: "时间天气", children: <ContextPreview snapshot={snapshot} forecast={tools.weather} /> },
          { key: "candidates", label: "候选", children: <PlanComparison snapshot={snapshot} /> },
          { key: "trace", label: "工作轨迹", children: <TracePreview events={own} /> }
        ]}
      />
      <Button block icon={<CopyOutlined />} onClick={onCopy} disabled={!snapshot}>
        复制摘要
      </Button>
      </>}
    </Drawer>
  </>;
}

function ItineraryPreview({ snapshot }: { snapshot: AgentSnapshot | null }) {
  return (
    <List
      dataSource={snapshot?.itinerary ?? []}
      locale={{ emptyText: "暂无行程草案" }}
      renderItem={(day) => (
        <List.Item>
          <Col>
            <Text strong>{day.title}</Text>
            <div className="meta-line">{[day.morning, day.afternoon, day.evening].join(" / ")}</div>
          </Col>
        </List.Item>
      )}
    />
  );
}

function BudgetPreview({ snapshot }: { snapshot: AgentSnapshot | null }) {
  const total = selectedTotal(snapshot);
  const evaluation = snapshot?.plan_evaluation;
  return (
    <Space direction="vertical" className="drawer-stack">
      <Statistic title="已选报价估算" value={total || "待核实"} suffix={total ? "CNY" : ""} />
      {evaluation?.recommendation_reason ? <Alert type={evaluation.budget_status === "over_budget" ? "warning" : "success"} showIcon message={evaluation.recommendation_reason} /> : null}

      <Alert type="warning" showIcon message="当前不会发生真实支付、出票、酒店预订或门票预订。" />
    </Space>
  );
}

function QuotePreview({ quotes }: { quotes: QuoteOption[] }) {
  return (
    <List
      dataSource={quotes}
      locale={{ emptyText: "预算阶段后展示报价" }}
      renderItem={(quote) => (
        <List.Item>
          <Col>
            <Text strong>{quote.name}</Text>
            <div className="meta-line">
              {quote.provider} · {quote.price_cny} CNY
            </div>
          </Col>
        </List.Item>
      )}
    />
  );
}

function MealPreview({ snapshot }: { snapshot: AgentSnapshot | null }) {
  return (
    <List
      dataSource={snapshot?.meal_recommendations ?? []}
      locale={{ emptyText: "暂无餐饮推荐" }}
      renderItem={(meal) => (
        <List.Item>
          <Col>
            <Text strong>第 {meal.day} 天 {mealLabel(meal.meal_type)} · {meal.name}</Text>
            <div className="meta-line">
              {meal.area} · {meal.estimated_cny ? `约 ${meal.estimated_cny} CNY` : "餐费待核对"}
              {meal.kid_friendly ? " · 适合儿童" : ""}
            </div>
            <div className="meta-line">{meal.why_fit}{meal.notes ? ` ${meal.notes}` : ""}</div>
          </Col>
        </List.Item>
      )}
    />
  );
}

function PhotoSpotPreview({ snapshot }: { snapshot: AgentSnapshot | null }) {
  return (
    <List
      dataSource={snapshot?.photo_spots ?? []}
      locale={{ emptyText: "暂无打卡拍照建议" }}
      renderItem={(spot) => (
        <List.Item>
          <Col>
            <Text strong>{spot.spot_name}</Text>
            <div className="meta-line">{spot.best_time} · {spot.pose_idea}</div>
            <div className="meta-line">{spot.route_hint}</div>
            {spot.xhs_examples?.length ? (
              <div className="xhs-example-list">
                {spot.xhs_examples.slice(0, 3).map((example) => (
                  <a key={example.url} href={example.url} target="_blank" rel="noreferrer">
                    {example.title}{example.author ? ` · ${example.author}` : ""}
                    {example.excerpt && <div className="meta-line">{example.excerpt}</div>}
                  </a>
                ))}
              </div>
            ) : (
              <div className="meta-line">暂未获取到小红书示例。</div>
            )}
          </Col>
        </List.Item>
      )}
    />
  );
}

function ContextPreview({ snapshot,forecast }: { snapshot: AgentSnapshot | null; forecast?:WeatherContext }) {
  const temporal = snapshot?.temporal_context;
  const holiday = snapshot?.holiday_context;
  const weather = forecast ?? snapshot?.weather_context;
  return (
    <Space direction="vertical" className="drawer-stack">
      <Alert
        type="info"
        showIcon
        message={temporal?.resolved_date_label ? `日期解析：${temporal.resolved_date_label}` : "暂未解析到相对日期"}
        description={temporal?.explanation ?? "如果用户提供本周末、明天等表达，Agent 会在这里展示解析结果。"}
      />
      {holiday ? (
        <Alert
          type={holiday.crowding_risk === "high" ? "warning" : "success"}
          showIcon
          message={`假期/周末风险：${holiday.crowding_risk}`}
          description={holiday.notes.join(" ")}
        />
      ) : null}
      {weather && <WeatherDetails weather={weather} />}
    </Space>
  );
}

function TracePreview({ events }: { events: AgentEvent[] }) {
  const traceItems = events
    .filter((event) => ["agent.plan", "agent.progress", "agent.tool", "agent.rationale", "agent.error", "agent.completed"].includes(event.event))
    .map((event) => ({
      color: event.event === "agent.error" ? "red" : event.event === "agent.tool" ? "green" : "blue",
      content: (
        <div>
          <Text strong>{traceTitle(event)}</Text>
          <div className="meta-line">{traceDescription(event)}</div>
        </div>
      )
    }));
  return <Timeline items={traceItems.length ? traceItems : [{ content: "暂无工作轨迹" }]} />;
}

function ThinkingTimeline({ events }: { events: AgentEvent[] }) {
  const thinkingEvents = events.filter((event) =>
    ["agent.plan", "agent.thinking", "agent.progress", "agent.tool", "agent.rationale", "agent.error", "agent.completed"].includes(event.event),
  );
  const collapsedEvents = collapseDuplicateThinkingEvents(thinkingEvents);
  const newestEvents = [...collapsedEvents].reverse();
  if (!newestEvents.length) {
    return <div className="meta-line">暂无思考过程</div>;
  }
  return (
    <div className="thinking-process-list">
      {newestEvents.map((item, index) => (
        <ThinkingProcessCard key={`${item.event.event}-${item.event.created_at}-${index}`} event={item.event} repeatCount={item.repeatCount} />
      ))}
    </div>
  );
}

function collapseDuplicateThinkingEvents(events: AgentEvent[]) {
  return events.reduce<Array<{ event: AgentEvent; repeatCount: number }>>((items, event) => {
    const previous = items.at(-1);
    if (previous && thinkingEventKey(previous.event) === thinkingEventKey(event)) {
      previous.repeatCount += 1;
      return items;
    }
    return [...items, { event, repeatCount: 1 }];
  }, []);
}

function thinkingEventKey(event: AgentEvent) {
  const status = thinkingStatus(event).key;
  const evidence = event.event === "agent.thinking" ? event.data.evidence.join("|") : "";
  return [event.event, status, traceTitle(event), traceDescription(event), evidence].join("::");
}
