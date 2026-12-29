import { WeatherDetails } from "./WeatherDetails";
import { DayActivities } from "./DayActivities";
import { Button, Card, Flex, Space, Tag, Typography } from "antd";
import { CopyOutlined, FileDoneOutlined } from "@ant-design/icons";
import type { AgentSnapshot, DateRange, QuoteOption } from "../types";
import { mealLabel, selectedQuoteOptions, selectedTotal } from "../selectors/agentSelectors";

const { Text, Paragraph } = Typography;

export function FinalOutputCard({
  snapshot,
  resultReady,
  onOpen,
  onCopy
}: {
  snapshot: AgentSnapshot | null;
  resultReady: boolean;
  onOpen: () => void;
  onCopy: () => void;
}) {
  if (!snapshot || !resultReady) {
    return null;
  }
  const selectedQuotes = selectedQuoteOptions(snapshot);
  const total = selectedTotal(snapshot);
  const evaluation = snapshot.plan_evaluation;
  const recommendedPlan = snapshot.candidate_plans?.find((plan) => plan.id === evaluation?.recommended_plan_id) ?? snapshot.candidate_plans?.[0];
  const risks = evaluation?.risks?.length ? evaluation.risks : snapshot.domain_knowledge?.risks ?? [];
  const knowledgeTips = snapshot.domain_knowledge?.tips ?? [];
  return (
    <Card className={`final-output-card ${resultReady ? "ready" : ""}`}>
      <Flex align="center" justify="space-between">
        <Space>
          <FileDoneOutlined />
          <Text strong>{resultReady ? "最终方案" : "当前方案快照"}</Text>
          <Tag color={resultReady ? "success" : "default"}>{resultReady ? "完成" : "草案"}</Tag>
        </Space>
        <Space>
          <Button onClick={onOpen}>预览</Button>
          <Button icon={<CopyOutlined />} onClick={onCopy}>复制摘要</Button>
        </Space>
      </Flex>
      <Paragraph className="final-summary">{snapshot.summary}</Paragraph>
      <div className="final-plan-preview">
        {recommendedPlan || evaluation ? (
          <section>
            <Text className="final-section-title">推荐结论</Text>
            {recommendedPlan ? (
              <div className="final-highlight">
                <Text strong>{recommendedPlan.title}</Text>
                <div className="meta-line">{evaluation?.recommendation_reason ?? recommendedPlan.strategy}</div>
              </div>
            ) : null}
            {typeof evaluation?.budget_gap_cny === "number" ? (
              <div className={`budget-status ${evaluation.budget_gap_cny > 0 ? "over" : "ok"}`}>
                {evaluation.budget_gap_cny > 0 ? `预算缺口约 ${evaluation.budget_gap_cny} 元` : "当前真实报价在预算内"}
              </div>
            ) : null}
          </section>
        ) : null}
        <ItinerarySection snapshot={snapshot} />
        <MealSection snapshot={snapshot} />
        <PhotoSection snapshot={snapshot} />
        <EnvironmentSection snapshot={snapshot} />
        <KnowledgeSection tips={knowledgeTips} />
        <HotelOptionsSection snapshot={snapshot} />
        <BudgetSection snapshot={snapshot} selectedQuotes={selectedQuotes} total={total} />
        <OrderSection snapshot={snapshot} />
        <CandidateSection snapshot={snapshot} />
        <RiskSection risks={risks} />
      </div>
    </Card>
  );
}

function ItinerarySection({ snapshot }: { snapshot: AgentSnapshot }) {
  return (
    <section>
      <Text className="final-section-title">行程规划</Text>
      {snapshot.itinerary.length ? (
        <div className="final-itinerary-list">
          {snapshot.itinerary.map((day) => (
            <div className="final-day" key={String(day.day)}>
              <Text strong>{day.title}</Text>
              <DayActivities day={day} />
            </div>
          ))}
        </div>
      ) : (
        <div className="meta-line">暂无结构化行程。点击预览查看完整过程产物。</div>
      )}
    </section>
  );
}

function MealSection({ snapshot }: { snapshot: AgentSnapshot }) {
  return (
    <section>
      <Text className="final-section-title">餐饮推荐</Text>
      {snapshot.meal_recommendations?.length ? (
        <div className="final-compact-list">
          {snapshot.meal_recommendations.slice(0, 3).map((meal) => (
            <div className="final-compact-row" key={`${meal.day}-${meal.meal_type}-${meal.name}`}>
              <span>{mealLabel(meal.meal_type)} · {meal.area}</span>
              <span>{meal.estimated_cny ? `约 ${meal.estimated_cny} 元` : "餐费待核对"}</span>
              <div className="meta-line">{meal.name}：{meal.why_fit}</div>
            </div>
          ))}
        </div>
      ) : (
        <div className="meta-line">暂无餐饮推荐。点击预览查看完整过程产物。</div>
      )}
    </section>
  );
}

function PhotoSection({ snapshot }: { snapshot: AgentSnapshot }) {
  return (
    <section>
      <Text className="final-section-title">打卡拍照</Text>
      {snapshot.photo_spots?.length ? (
        <div className="final-compact-list">
          {snapshot.photo_spots.slice(0, 2).map((spot) => (
            <div className="final-compact-row" key={spot.spot_name}>
              <span>{spot.spot_name}</span>
              <span>{spot.xhs_examples?.length ? `${spot.xhs_examples.length} 条小红书` : "无小红书引用"}</span>
              <div className="meta-line">{spot.best_time} · {spot.pose_idea}</div>
            </div>
          ))}
        </div>
      ) : (
        <div className="meta-line">暂无打卡点。点击预览查看完整过程产物。</div>
      )}
    </section>
  );
}

function EnvironmentSection({ snapshot }: { snapshot: AgentSnapshot }) {
  const temporal = snapshot.temporal_context;
  const holiday = snapshot.holiday_context;
  const weather = snapshot.weather_context;
  if (!temporal && !holiday && !weather) {
    return null;
  }
  return (
    <section>
      <Text className="final-section-title">出行环境</Text>
      <div className="meta-line">
        {formatDateRange(temporal?.date_range) || "日期未明确"}
        {holiday ? ` · 客流风险 ${holiday.crowding_risk}` : ""}
      </div>
      {weather && <WeatherDetails weather={weather} />}
    </section>
  );
}

function HotelOptionsSection({ snapshot }: { snapshot: AgentSnapshot }) {
  const lodgingSuggestions = snapshot.domain_knowledge?.lodging_suggestions ?? [];
  if (!snapshot.hotel_options?.length && !lodgingSuggestions.length) {
    return null;
  }
  return (
    <section>
      <Text className="final-section-title">{snapshot.hotel_options?.length ? "住宿备选" : "住宿建议"}</Text>
      {snapshot.hotel_options?.length ? (
        <div className="final-compact-list">
          {snapshot.hotel_options.slice(0, 3).map((hotel) => (
            <div className="final-compact-row" key={hotel.id}>
              <span>{hotel.name}</span>
              <span>{quotePriceLabel(hotel)}</span>
              {hotel.metadata?.price_note ? <div className="meta-line">{hotel.metadata.price_note}</div> : null}
            </div>
          ))}
        </div>
      ) : (
        <ul className="risk-list">
          {lodgingSuggestions.slice(0, 3).map((suggestion) => <li key={suggestion}>{suggestion}</li>)}
        </ul>
      )}
    </section>
  );
}

function BudgetSection({ snapshot, selectedQuotes, total }: { snapshot: AgentSnapshot; selectedQuotes: ReturnType<typeof selectedQuoteOptions>; total: number }) {
  const hasAnyQuote = snapshot.transport_options.length + snapshot.hotel_options.length + snapshot.attraction_options.length > 0;
  return (
    <section>
      <Text className="final-section-title">推荐报价估算</Text>
      <div className="final-quote-list">
        {selectedQuotes.length ? selectedQuotes.map((quote) => (
          <div className="final-quote" key={quote.id}>
            <span>{quote.name}</span>
            <span>{quotePriceLabel(quote)}</span>
          </div>
        )) : (
          <div className="meta-line">{hasAnyQuote ? "已有报价但未形成推荐组合。" : "未接入真实报价，不能给出交通、住宿或门票实时价格。"}</div>
        )}
        {total ? <div className="final-total">{hasEstimatedQuotes(selectedQuotes) ? "约" : ""}合计 {total} 元</div> : null}
      </div>
    </section>
  );
}

function quotePriceLabel(quote: QuoteOption) {
  return quote.metadata?.price_label || (quote.price_cny ? `${quote.price_cny} 元` : "待确认");
}

function hasEstimatedQuotes(quotes: QuoteOption[]) {
  return quotes.some((quote) => quote.metadata?.is_estimate);
}

function formatDateRange(range?: DateRange | null) {
  if (!range) {
    return "";
  }
  const period = (value?: string | null) => ({ morning: "上午", afternoon: "下午" }[value || ""] ?? "");
  return `${range.start} ${period(range.start_period)} 至 ${range.end} ${period(range.end_period)}`.trim();
}

function KnowledgeSection({ tips }: { tips: string[] }) {
  if (!tips.length) {
    return null;
  }
  return (
    <section>
      <Text className="final-section-title">执行提示</Text>
      <ul className="risk-list">
        {tips.slice(0, 3).map((tip) => <li key={tip}>{tip}</li>)}
      </ul>
    </section>
  );
}

function OrderSection({ snapshot }: { snapshot: AgentSnapshot }) {
  return (
    <section>
      <Text className="final-section-title">订单状态</Text>
      <div className="meta-line">
        {snapshot.bookings.length
          ? `已生成 ${snapshot.bookings.length} 个 mock 订单，仅用于方案确认，不代表真实支付、出票或预订。`
          : "尚未生成 mock 订单。"}
      </div>
    </section>
  );
}

function CandidateSection({ snapshot }: { snapshot: AgentSnapshot }) {
  if (!snapshot.candidate_plans?.length) {
    return null;
  }
  return (
    <section>
      <Text className="final-section-title">备选方案</Text>
      <div className="candidate-list">
        {snapshot.candidate_plans.slice(0, 3).map((plan) => (
          <div className="candidate-row" key={plan.id}>
            <span>{plan.title}</span>
            <span>{plan.estimated_total_cny} 元估算</span>
          </div>
        ))}
      </div>
    </section>
  );
}

function RiskSection({ risks }: { risks: string[] }) {
  if (!risks.length) {
    return null;
  }
  return (
    <section>
      <Text className="final-section-title">关键风险</Text>
      <ul className="risk-list">
        {risks.slice(0, 3).map((risk) => <li key={risk}>{risk}</li>)}
      </ul>
    </section>
  );
}
