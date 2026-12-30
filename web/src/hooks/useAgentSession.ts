import { useOrigin } from "./useOrigin";
import { afterAcknowledgement } from "../selectors/replySync";
import { clearDraft, draftKey } from "../decisionDraft";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createSession, fetchPlanDetail, fetchRecentPlans, sendMessage } from "../api";
import type { AgentEvent, AgentSession, ControlEvent, RecentPlan } from "../types";
import { applyAgentEvent, awaitingDestination, mergeEvent, useAgentEvents } from "./useAgentEvents";

export function planRouteFor(sessionId: string) {
  return `#/plans/${encodeURIComponent(sessionId)}`;
}

export function planIdFromLocation(hash = window.location.hash) {
  const match = hash.match(/^#\/plans\/([^/]+)$/);
  // 链接被截断时百分号序列可能不完整，避免解码异常中断后续路由监听。
  try {
    return match ? decodeURIComponent(match[1]) : "";
  } catch {
    return null;
  }
}

export function useAgentSession(onError: (message: string) => void) {
  const [session, setSession] = useState<AgentSession | null>(null);
  const [input, setInput] = useState("");
  const origin=useOrigin(!session,input);
  // 补充草稿按行程留在本页内存中，切换会话不串用，不写入浏览器持久存储。
  const [notes, setNotes] = useState<ReadonlyMap<string,string>>(() => new Map());
  const advice = session ? notes.get(session.id) ?? "" : "";
  function setAdvice(value: string) {
    if (!session) return;
    setNotes(current => {
      const next = new Map(current);
      if (value) next.set(session.id, value);
      else next.delete(session.id);
      return next;
    });
  }
  // 只在提交请求在途时缓存增量，正常浏览不复制整条事件流。
  const inFlight = useRef<AgentEvent[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [recentPlans, setRecentPlans] = useState<RecentPlan[]>([]);
  const [recentLoading, setRecentLoading] = useState(false);
  const [events, setEvents] = useState<AgentEvent[]>([]);
  // 一个页面只接受最近一次导航的结果，迟到的详情不能改变地址、错误提示或加载状态。
  const navigation = useRef(0);
  // 建单和首次回复可能先后触发列表更新，只接收最近一次读取。
  const recentRequest = useRef(0);

  const latestSnapshot = session && !awaitingDestination(session) ? session.snapshots.at(-1) ?? null : null;
  const pendingDecision = session?.pending_decision ?? null;
  const activeSessionId = session?.id ?? null;
  // 已交付后仍可在原对话提出修改，后端重新进入规划，不重复提交订单。
  const showComposer = !pendingDecision;
  const traceEvents = useMemo(
    () =>
      events.filter((event) =>
        ["agent.plan", "agent.thinking", "agent.progress", "agent.tool", "agent.rationale", "agent.completed", "agent.error"].includes(event.event),
      ),
    [events]
  );
  const latestThinkingEvent = useMemo(
    () => {
      const terminalTraceEvent = traceEvents
        .filter((event) => event.event === "agent.completed" || event.event === "agent.error")
        .at(-1);
      if (terminalTraceEvent?.event === "agent.completed" || terminalTraceEvent?.event === "agent.error") {
        return terminalTraceEvent;
      }
      return traceEvents.filter((event) => event.event === "agent.thinking" || event.event === "agent.progress").at(-1) ?? traceEvents.at(-1);
    },
    [traceEvents],
  );

  const handleEvent = useCallback((event: AgentEvent) => {
    inFlight.current?.push(event);
    setEvents((current) => mergeEvent(current, event));
    setSession((current) => applyAgentEvent(current, event));
  }, []);

  const disconnected=useAgentEvents(session?.id, handleEvent);

  /** 断流时也回显服务端确认的操作。跳到其他行程后丢弃迟到的响应。 */
  function acceptControl(event: ControlEvent) {
    setEvents(current => current.some(e => e.session_id === event.session_id) ? mergeEvent(current, event) : current);
  }

  async function refreshRecentPlans() {
    const ticket = ++recentRequest.current;
    setRecentLoading(true);
    try {
      const plans = await fetchRecentPlans();
      if (ticket === recentRequest.current) setRecentPlans(plans);
    } catch (error) {
      if (ticket === recentRequest.current) onError(error instanceof Error ? error.message : "加载最近任务失败");
    } finally {
      if (ticket === recentRequest.current) setRecentLoading(false);
    }
  }

  useEffect(() => {
    void refreshRecentPlans();
    // Load persisted local tasks once on page entry.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // 事件流不重复传送整份出行要求。进入新问题或交付时从轻量列表同步路线标题。
  const milestone = pendingDecision?.id ?? (session?.stage === "completed" ? activeSessionId : null);
  useEffect(() => {
    if (milestone) void refreshRecentPlans();
  }, [milestone]);

  useEffect(() => {
    function loadPlanFromRoute() {
      const sessionId = planIdFromLocation();
      if (sessionId) {
        void loadPlan(sessionId, { updateRoute: false });
      } else {
        // 浏览器后退到空地址时还原编辑区，保留尚未提交的首页要求，不追加历史条目。
        leaveSession();
        if (sessionId === null) {
          window.history.replaceState(null,"","#/");
          onError("行程链接无效，请从最近行程重新打开。");
        }
      }
    }

    loadPlanFromRoute();
    window.addEventListener("hashchange", loadPlanFromRoute);
    return () => window.removeEventListener("hashchange", loadPlanFromRoute);
    // Route hydration should only bind once.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // 等待期间可能正在输入补充。问题到达时保留草稿，只有主动带入或成功发送才清除。

  async function start() {
    if (!input.trim()) {
      return;
    }
    // 新建与读档共用导航序号，晚返回的建单不抢占其它任务。
    const ticket=++navigation.current;
    setLoading(true);
    setEvents([]);
    try {
      const startCity=await origin.ready();
      if(ticket!==navigation.current)return;
      const created = await createSession(input.trim(),startCity.city.trim(),startCity.source==="browser"||startCity.source==="ip");
      if(ticket!==navigation.current)return;
      setSession(created);
      setInput("");
      window.history.replaceState(null, "", planRouteFor(created.id));
      void refreshRecentPlans();
    } catch (error) {
      if(ticket===navigation.current)onError(error instanceof Error ? error.message : "创建会话失败");
    } finally {
      if(ticket===navigation.current)setLoading(false);
    }
  }

  async function submit(message: string, researchScope?: "public" | "rates") {
    if (!session || loading || inFlight.current) {
      return;
    }
    // 仅接收仍属于当前导航的回复，不能把旧行程覆盖到新页面。
    const ticket=navigation.current;
    const text = message.trim();
    if (!text) {
      onError("先选择建议或输入你的修改。");
      return;
    }
    const received: AgentEvent[] = [];
    inFlight.current = received;
    setLoading(true);
    try {
      const updated = await sendMessage({
        sessionId: session.id,
        previous:session.messages.filter(m=>m.role==="assistant").at(-1),
        decisionId: pendingDecision?.id,
        researchScope,
        message: text
      });
      // 收到成功响应再清除暂存。请求失败时仍能从本标签恢复并重试。
      if (pendingDecision) clearDraft(draftKey(session.id, pendingDecision.id));
      // 即便已经跳到另一条行程，也仅清除本会话已成功发送的同一份草稿。
      setNotes(current => {
        if (current.get(session.id)?.trim() !== text) return current;
        const next = new Map(current);
        next.delete(session.id);
        return next;
      });
      if(ticket!==navigation.current)return;
      const tail = afterAcknowledgement(updated, received);
      setSession(tail.reduce<AgentSession | null>(applyAgentEvent, updated));
      void refreshRecentPlans();
    } catch (error) {
      if(ticket===navigation.current)onError(error instanceof Error ? error.message : "发送失败");
    } finally {
      if (inFlight.current === received) inFlight.current = null;
      if(ticket===navigation.current)setLoading(false);
    }
  }

  async function loadPlan(sessionId: string, options: { updateRoute?: boolean } = {}) {
    const ticket = ++navigation.current;
    setLoading(true);
    try {
      const detail = await fetchPlanDetail(sessionId);
      if (ticket !== navigation.current) return;
      inFlight.current = null;
      setSession(detail.session);
      setEvents(detail.session.events ?? []);
      if (options.updateRoute !== false) {
        window.history.pushState(null, "", planRouteFor(sessionId));
      }
    } catch (error) {
      if (ticket === navigation.current) onError(error instanceof Error ? error.message : "加载任务详情失败");
    } finally {
      if (ticket === navigation.current) setLoading(false);
    }
  }

  function leaveSession() {
    navigation.current++;
    setLoading(false);
    setSession(null);
    setEvents([]);
    inFlight.current = null;
  }

  function newPlan() {
    leaveSession();
    setInput("");
    window.history.pushState(null, "", "#/");
  }

  return {
    session,
    setSession,
    activeSessionId,
    disconnected,
    acceptControl,
    input,
    setInput, origin,
    advice,
    setAdvice,
    loading,
    recentPlans,
    recentLoading,
    refreshRecentPlans,
    events,
    traceEvents,
    latestThinkingEvent,
    latestSnapshot,
    pendingDecision,
    showComposer,
    start,
    submit,
    loadPlan,
    newPlan
  };
}
