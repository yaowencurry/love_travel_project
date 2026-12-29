import { DayActivities } from "./DayActivities";
import { Button, Card, Flex, Skeleton, Space, Tag, Typography } from "antd";
import { CopyOutlined, FileDoneOutlined } from "@ant-design/icons";
import type { AgentSnapshot, PlanBlock } from "../types";
import { mealLabel } from "../selectors/agentSelectors";

const { Text, Paragraph } = Typography;

export function PlanBlockStream({
  snapshot,
  children,
  sessionId,
  resultReady,
  onOpen,
  onCopy
}: {
  sessionId?: string;
  children?: React.ReactNode;
  snapshot: AgentSnapshot | null;
  resultReady: boolean;
  onOpen: () => void;
  onCopy: () => void;
}) {
  // 归档只展示每个类别的最终结果，过程中的加载占位仍可在工作记录查看。
  const history = blocksForSnapshot(snapshot);
  const blocks = resultReady
    ? [...new Map(history.filter(block => block.status !== "running").map(block => [block.kind, block])).values()]
    : history;
  if (!snapshot || !blocks.length) {
    return null;
  }
  return (
    <Card className={`final-output-card plan-block-stream ${resultReady ? "ready" : "draft"}`}>
      <Flex align="center" justify="space-between">
        <Space>
          <FileDoneOutlined />
          <Text strong>{resultReady ? "最终方案" : "当前方案"}</Text>
          <Tag color={resultReady ? "success" : "default"}>{resultReady ? "完成" : "生成中"}</Tag>
        </Space>
        <Space>
          {/* 下载读取服务器的最新归档，进行中的草案没有导出入口。 */}
          {resultReady && sessionId && <Button href={`/api/plans/${encodeURIComponent(sessionId)}/export`} download>导出行程</Button>}
          <Button onClick={onOpen}>预览</Button>
          <Button icon={<CopyOutlined />} onClick={onCopy}>复制摘要</Button>
        </Space>
      </Flex>
      {snapshot.summary ? <Paragraph className="final-summary">{snapshot.summary}</Paragraph> : null}
      <div className="plan-block-list" aria-label={resultReady ? "最终方案区块" : "当前方案区块"}>
        {blocks.map((block) => <PlanBlockItem key={`${block.stage}-${block.kind}`} block={block} />)}
      </div>
      {resultReady && children}
    </Card>
  );
}

function PlanBlockItem({ block }: { block: PlanBlock }) {
  const running = block.status === "running";
  return (
    <section data-kind={block.kind} className={`plan-block-item ${block.status}`}>
      <div className="plan-block-head">
        <Text className="final-section-title">{block.title}</Text>
        <Tag className={`server-status-tag ${running ? "running" : block.status === "error" ? "error" : "completed"}`}>
          {block.title === "行程草案" ? "核对中" : running ? "生成中" : block.status === "degraded" ? "降级" : block.status === "error" ? "失败" : "已完成"}
        </Tag>
      </div>
      {block.title === "行程草案" && <div role="status">{block.summary}</div>}
      {running ? <Skeleton active paragraph={{ rows: 2 }} title={false} className="plan-block-skeleton" /> : <BlockSummary block={block} />}
    </section>
  );
}

function BlockSummary({ block }: { block: PlanBlock }) {
  if (block.kind === "itinerary" && block.payload.itinerary?.length) {
    return (
      <div className="final-itinerary-list">
        {block.payload.itinerary.map((day) => (
          <div className="final-day" key={String(day.day)}>
            <Text strong>{day.title}</Text>
            <DayActivities day={day} />
          </div>
        ))}
      </div>
    );
  }
  if (block.kind === "meals" && block.payload.meal_recommendations?.length) {
    return (
      <div className="final-compact-list">
        {block.payload.meal_recommendations.slice(0, 3).map((meal) => (
          <div className="final-compact-row" key={`${meal.day}-${meal.meal_type}-${meal.name}`}>
            <span>{mealLabel(meal.meal_type)} · {meal.area}</span>
            <span>{meal.estimated_cny ? `约 ${meal.estimated_cny} 元` : "餐费待核对"}</span>
            <div className="meta-line">{meal.name}：{meal.why_fit}</div>
          </div>
        ))}
      </div>
    );
  }
  if (block.kind === "photos" && block.payload.photo_spots?.length) {
    return (
      <div className="final-compact-list">
        {block.payload.photo_spots.slice(0, 2).map((spot) => (
          <div className="final-compact-row" key={spot.spot_name}>
            <span>{spot.spot_name}</span>
            <span>{spot.xhs_examples?.length ? `${spot.xhs_examples.length} 条小红书` : "无小红书引用"}</span>
            <div className="meta-line">{spot.best_time} · {spot.pose_idea}</div>
          </div>
        ))}
      </div>
    );
  }
  if (block.kind === "lodging") {
    const hotels = block.payload.hotel_options ?? [];
    const suggestions = block.payload.lodging_suggestions ?? [];
    return hotels.length ? (
      <div className="final-compact-list">
        {hotels.slice(0, 3).map((hotel) => (
          <div className="final-compact-row" key={hotel.id}>
            <span>{hotel.name}</span>
            <span>{hotel.metadata?.price_label || (hotel.price_cny ? `${hotel.price_cny} 元` : "待确认")}</span>
          </div>
        ))}
      </div>
    ) : <CompactList items={suggestions} fallback={block.summary} />;
  }
  if (block.kind === "budget") {
    const quotes = [
      ...(block.payload.transport_options ?? []),
      ...(block.payload.hotel_options ?? []),
      ...(block.payload.attraction_options ?? [])
    ];
    return quotes.length ? (
      <div className="final-quote-list">
        {quotes.slice(0, 3).map((quote) => (
          <div className="final-quote" key={quote.id}>
            <span>{quote.name}</span>
            <span>{quote.metadata?.price_label || `${quote.price_cny} 元`}</span>
          </div>
        ))}
      </div>
    ) : <div className="meta-line">{block.summary}</div>;
  }
  if (block.kind === "risks") {
    return <CompactList items={block.payload.risks ?? []} fallback={block.summary} />;
  }
  return <div className="meta-line">{block.summary}</div>;
}

function CompactList({ items, fallback }: { items: string[]; fallback: string }) {
  if (!items.length) {
    return <div className="meta-line">{fallback}</div>;
  }
  return (
    <ul className="risk-list">
      {items.slice(0, 3).map((item) => <li key={item}>{item}</li>)}
    </ul>
  );
}

function blocksForSnapshot(snapshot: AgentSnapshot | null) {
  if (!snapshot) {
    return [];
  }
  if (snapshot.blocks?.length) {
    return snapshot.blocks;
  }
  return deriveBlocksFromSnapshot(snapshot);
}

function deriveBlocksFromSnapshot(snapshot: AgentSnapshot): PlanBlock[] {
  const blocks: PlanBlock[] = [];
  if (snapshot.temporal_context || snapshot.holiday_context || snapshot.weather_context) {
    blocks.push({
      stage: snapshot.stage,
      kind: "environment",
      title: "出行环境",
      status: "completed",
      summary: snapshot.weather_context?.family_advice || snapshot.temporal_context?.explanation || "已整理出行环境。",
      payload: {
        temporal_context: snapshot.temporal_context,
        holiday_context: snapshot.holiday_context,
        weather_context: snapshot.weather_context,
        destination_context: snapshot.destination_context
      }
    });
  }
  if (snapshot.itinerary.length) {
    blocks.push({ stage: snapshot.stage, kind: "itinerary", title: "行程规划", status: "completed", summary: `已生成 ${snapshot.itinerary.length} 天游玩安排。`, payload: { itinerary: snapshot.itinerary } });
  }
  if (snapshot.meal_recommendations.length) {
    blocks.push({ stage: snapshot.stage, kind: "meals", title: "餐饮推荐", status: "completed", summary: `已生成 ${snapshot.meal_recommendations.length} 条餐饮建议。`, payload: { meal_recommendations: snapshot.meal_recommendations } });
  }
  if (snapshot.photo_spots.length) {
    blocks.push({ stage: snapshot.stage, kind: "photos", title: "打卡拍照", status: "completed", summary: `已生成 ${snapshot.photo_spots.length} 个打卡点。`, payload: { photo_spots: snapshot.photo_spots } });
  }
  return blocks;
}
