import { toolHint } from "./tripArtifacts.ts";
import type { AgentEvent, AgentSession, AgentStage, AgentSnapshot, QuoteOption } from "../types";

// 侧栏和执行记录共用同一组阶段文案，空值表示会话尚未开始。
export const stageLabels: Record<AgentStage | "", string> = {
  requirements_review: "需求确认",
  plan_draft: "行程草案",
  budget_tradeoff: "预算取舍",
  final_confirmation: "最终确认",
  completed: "完成",
  error: "错误",
  "": "未开始"
};

export function deriveTaskTitle(session: AgentSession | null) {
  if (session?.display_name) return session.display_name;
  const request = session?.trip_request;
  if (request) {
    // 完成后以当前日程长度为准，核对工具仍能读到原要求天数。
    const days=session?.stage==="completed"?session.snapshots.at(-1)?.itinerary.length:0;
    return `${request.origin} → ${request.destination} ${days||request.days} 天`;
  }
  return session?.messages.find(m=>m.role==="user")?.content.trim().split("\n")[0] || "新建行程";
}

export function selectedTotal(snapshot: AgentSnapshot | null) {
  if (!snapshot) {
    return 0;
  }
  return selectedQuoteOptions(snapshot).reduce((sum, quote) => sum + quote.price_cny, 0);
}

export function selectedQuoteOptions(snapshot: AgentSnapshot | null): QuoteOption[] {
  if (!snapshot) {
    return [];
  }
  const quotes = [...snapshot.transport_options, ...snapshot.hotel_options, ...snapshot.attraction_options];
  const selected = quotes.filter((quote) => snapshot.selected_quote_ids.includes(quote.id));
  const recommended = recommendedQuoteOptions(snapshot);
  return snapshot.selected_quote_ids.length ? selected : recommended;
}

export function recommendedQuoteOptions(snapshot: AgentSnapshot | null): QuoteOption[] {
  if (!snapshot) {
    return [];
  }
  const kinds = [snapshot.transport_options, snapshot.hotel_options, snapshot.attraction_options];
  return kinds.flatMap((options) => options.slice(0, 1));
}

export function allQuoteOptions(snapshot: AgentSnapshot | null): QuoteOption[] {
  return snapshot ? [...snapshot.transport_options, ...snapshot.hotel_options, ...snapshot.attraction_options] : [];
}

export function mealLabel(mealType: string) {
  return {
    breakfast: "早餐",
    lunch: "午餐",
    dinner: "晚餐",
    snack: "加餐"
  }[mealType] ?? mealType;
}

export function traceTitle(event: AgentEvent) {
  if (event.event === "agent.plan") return "正在处理";
  if (event.event === "agent.thinking") return event.data.title;
  if (event.event === "agent.progress") return "模型生成中";
  if (event.event === "agent.tool") return `调用工具：${event.data.tool}`;
  if (event.event === "agent.rationale") return "决策依据";
  if (event.event === "agent.completed") return "最终方案";
  if (event.event === "agent.error") return "执行错误";
  return event.event;
}

export function traceDescription(event: AgentEvent) {
  if (event.event === "agent.plan") {
    return `${event.data.current_plan} 下一步：${event.data.next_step}`;
  }
  if (event.event === "agent.tool") {
    return `${event.data.input_summary} ${toolHint(event.data)}`;
  }
  if (event.event === "agent.thinking") {
    return event.data.summary;
  }
  if (event.event === "agent.progress") {
    return event.data.message || "模型正在生成结构化方案。";
  }
  if (event.event === "agent.rationale") {
    return `${event.data.summary} ${event.data.risk}`;
  }
  if (event.event === "agent.error") {
    return event.data.message || "模型调用失败";
  }
  return "已写入当前方案快照。";
}

export function thinkingStatus(event: AgentEvent | undefined) {
  if (!event) return { key: "completed", label: "完成" };
  if (event.event === "agent.error") return { key: "error", label: "出错" };
  if (event.event === "agent.progress") return { key: "running", label: "思考中" };
  if (event.event === "agent.thinking") {
    if (event.data.status === "running") return { key: "running", label: "思考中" };
    if (event.data.status === "degraded") return { key: "degraded", label: "降级" };
    if (event.data.status === "error") return { key: "error", label: "出错" };
  }
  return { key: "completed", label: "完成" };
}

export type ServerRunStatus = {
  key: "completed" | "running" | "error";
  label: "完成" | "进行中" | "出错";
};

export function serverRunStatus(event: AgentEvent | undefined): ServerRunStatus {
  if (event?.event === "agent.error") {
    return { key: "error", label: "出错" };
  }
  if (event?.event === "agent.thinking") {
    if (event.data.status === "running") {
      return { key: "running", label: "进行中" };
    }
    if (event.data.status === "error") {
      return { key: "error", label: "出错" };
    }
    return { key: "completed", label: "完成" };
  }
  if (event?.event === "agent.tool") {
    if (event.data.status === "error") {
      return { key: "error", label: "出错" };
    }
    return event.data.status === "running" ? { key: "running", label: "进行中" } : { key: "completed", label: "完成" };
  }
  if (event?.event === "agent.plan" || event?.event === "agent.progress") {
    return { key: "running", label: "进行中" };
  }
  if (event?.event === "agent.rationale" || event?.event === "agent.completed") {
    return { key: "completed", label: "完成" };
  }
  return { key: "completed", label: "完成" };
}

export function buildDeliverySummary(session: AgentSession | null, snapshot: AgentSnapshot | null) {
  if (!session || !snapshot) {
    return "暂无方案摘要。";
  }
  const itinerary = snapshot.itinerary.map((day) => `${day.title}: ${day.morning} / ${day.afternoon} / ${day.evening}`).join("\n");
  return `${deriveTaskTitle(session)}\n${snapshot.summary}\n\n${itinerary}`;
}

export function isTraceEvent(event: AgentEvent) {
  return ["agent.plan", "agent.thinking", "agent.progress", "agent.tool", "agent.rationale", "agent.error", "agent.completed"].includes(event.event);
}
