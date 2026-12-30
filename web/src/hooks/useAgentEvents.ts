import { useEffect, useRef, useState } from "react";
import type { AgentEvent, AgentSession, PlanBlock } from "../types";

export const agentEventNames = [
  "session.created",
  "agent.stage",
  "agent.control",
  "agent.message",
  "agent.decision_required",
  "agent.destination_changed",
  "agent.snapshot",
  "agent.block",
  "agent.plan",
  "agent.thinking",
  "agent.reasoning",
  "agent.progress",
  "agent.tool",
  "agent.rationale",
  "agent.completed",
  "agent.error"
] as const;

export function useAgentEvents(
  sessionId: string | null | undefined,
  onEvent: (event: AgentEvent) => void,
) {
  const [lost,disconnect]=useState<string|null>(null);
  const eventSourceRef = useRef<EventSource | null>(null);

  useEffect(() => {
    if (!sessionId) {
      return undefined;
    }
    eventSourceRef.current?.close();
    const source = new EventSource(`/api/agent/sessions/${sessionId}/events`);
    eventSourceRef.current = source;
    // EventSource 会自行重连。连接恢复前保留最后一次数据，禁止向用户暗示仍在实时更新。
    source.onerror=()=>{if(eventSourceRef.current===source)disconnect(sessionId);};
    source.onopen=()=>{if(eventSourceRef.current===source)disconnect(null);};
    // 网络短暂中断时由 EventSource 自动重连。服务器会重放全量历史，
    // 在进入状态处理器前去重，避免重复追加草案或让已回答的问题再次出现。
    const delivered = new Set<string>();
    agentEventNames.forEach((name) => {
      source.addEventListener(name, (event) => {
        if (eventSourceRef.current !== source) return;
        const incoming = JSON.parse((event as MessageEvent).data) as AgentEvent;
        const key = `${incoming.event}-${incoming.created_at}`;
        if (incoming.session_id !== sessionId || delivered.has(key)) return;
        delivered.add(key);
        onEvent(incoming);
      });
    });
    return () => {
      eventSourceRef.current = null;
      source.close();
    };
  }, [sessionId, onEvent]);
  return !!sessionId&&lost===sessionId;
}

export function applyAgentEvent(session: AgentSession | null, event: AgentEvent): AgentSession | null {
  if (!session || session.id !== event.session_id) {
    return session;
  }
  // 读档已包含当时的消息、快照和服务端校正后的确认题。订阅重放旧事件只用于
  // 展示历史，不能再覆盖本地最新版本，尤其不能把已改为单选的人数题改回多选。
  if (session.events?.some(saved=>saved.event===event.event&&saved.created_at===event.created_at)) {
    return session;
  }
  if (event.event === "agent.stage") {
    return { ...session, stage: event.data.stage, pending_decision: null };
  }
  if (event.event === "agent.message") {
    const message = event.data;
    if (!message.id || session.messages.some((item) => item.id === message.id)) {
      return session;
    }
    return { ...session, messages: [...session.messages, message] };
  }
  if (event.event === "agent.destination_changed") {
    const update = event.data;
    // 只采纳当前用户消息对应的换址通知。浏览器可能合并过临时区块，以本地版本数划分历史。
    if (session.messages.filter(message => message.role === "user").at(-1)?.id !== update.message_id) return session;
    return { ...session, trip_request: update.request, pending_decision: null, result: null,
      destination_update: { ...update, snapshot_count: session.snapshots.length } };
  }
  if (event.event === "agent.snapshot") {
    const snapshot = event.data;
    return { ...session, stage: snapshot.stage, snapshots: [...session.snapshots, snapshot] };
  }
  if (event.event === "agent.block") {
    // 换址后的首个进度块不写回旧草案；正式快照到来时按原有流程展示。
    const snapshots = awaitingDestination(session)
      ? [...session.snapshots, ...mergeBlockIntoSnapshots([], event.data)]
      : mergeBlockIntoSnapshots(session.snapshots, event.data);
    return { ...session, snapshots };
  }
  if (event.event === "agent.decision_required") {
    const decision = event.data;
    return { ...session, stage: decision.stage, pending_decision: decision };
  }
  if (event.event === "agent.completed") {
    // 提交改动时的 HTTP 回包可能仍是上一轮目的地。日程由快照更新，标题、详情和地图
    // 则共用 trip_request，必须在交付时一起切换。缺少完整需求时沿用原有读档逻辑。
    const request = session.trip_request;
    const destination = event.data?.itinerary?.destination?.trim();
    const trip_request = request && destination && destination !== request.destination
      ? { ...request, destination }
      : request;
    return { ...session, stage: "completed", pending_decision: null, result: event.data, trip_request };
  }
  if (event.event === "agent.error") {
    return { ...session, stage: "error", pending_decision: null };
  }
  return session;
}

/** 旧版仍保留给“上次已完成的行程”，当前产物在新数据到达前留空。 */
export function awaitingDestination(session: AgentSession) {
  return !!session.destination_update && session.snapshots.length <= session.destination_update.snapshot_count;
}

function mergeBlockIntoSnapshots(snapshots: AgentSession["snapshots"], block: PlanBlock) {
  const latest = snapshots.at(-1) ?? {
    stage: block.stage,
    summary: "",
    itinerary: [],
    transport_options: [],
    hotel_options: [],
    attraction_options: [],
    selected_quote_ids: [],
    bookings: [],
    candidate_plans: [],
    meal_recommendations: [],
    photo_spots: [],
    blocks: [],
  };
  // 新一轮的进度块不属于已经交付的版本，避免暂停或断线后丢失原日程。
  if (latest.stage === "completed") return snapshots;
  const blocks = mergePlanBlock(latest.blocks ?? [], block);
  const nextSnapshot = { ...latest, stage: block.stage, blocks };
  return snapshots.length ? [...snapshots.slice(0, -1), nextSnapshot] : [nextSnapshot];
}

function mergePlanBlock(blocks: NonNullable<AgentSession["snapshots"][number]["blocks"]>, block: NonNullable<AgentSession["snapshots"][number]["blocks"]>[number]) {
  const filtered = blocks.filter((item) => item.kind !== block.kind || item.stage !== block.stage);
  const order = ["environment", "itinerary", "meals", "photos", "lodging", "budget", "risks"];
  return [...filtered, block].sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind));
}

export function mergeEvent(current: AgentEvent[], next: AgentEvent) {
  const key = `${next.event}-${next.created_at}`;
  if (current.some((item) => `${item.event}-${item.created_at}` === key)) {
    return current;
  }
  return [...current, next];
}
