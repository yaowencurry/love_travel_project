import { allowDefaultCity } from "./origin";
import { modelPost } from "./modelAccess";
import {prepareTurn} from "./coach/turn";
import type { AgentAction, AgentSession, ControlEvent, PlanDetail, RecentPlan } from "./types";

export async function createSession(message: string, city = "", located=false): Promise<AgentSession> {
  const post = modelPost();
  const turn = await prepareTurn("draft",message,post,located&&allowDefaultCity(message)?city:"");
  // 历史偏好中明确填写了起点时沿用原值。城市与用户原文分开发送。
  const origin_hint=city && allowDefaultCity(message,turn?.hints?.instructions) ? city : undefined;
  if (origin_hint && !/^[\p{L}· -]{2,24}$/u.test(origin_hint)) throw new Error("请填写城市名，或清空出发地后继续");
  const response = await post("/api/agent/sessions", { message, travel_hints: turn?.hints, origin_hint });
  const session=await parseResponse<AgentSession>(response);
  turn?.finish(session.id);
  return session;
}

export async function sendMessage(params: {
  sessionId: string;
  message: string;
  decisionId?: string;
  researchScope?: "public" | "rates";
  action?: AgentAction;
  previous?: AgentSession["messages"][number];
}): Promise<AgentSession> {
  const post = modelPost();
  const turn = await prepareTurn(params.sessionId,params.message,post,"",params.previous);
  const response = await post(`/api/agent/sessions/${params.sessionId}/messages`, {
    message: params.message,
    travel_hints: turn?.hints,
    decision_id: params.decisionId,
    research_scope: params.researchScope,
    action: params.action,
  });
  const session=await parseResponse<AgentSession>(response);
  turn?.finish(session.id);
  return session;
}

export async function fetchRecentPlans(): Promise<RecentPlan[]> {
  const response = await fetch("/api/plans/recent");
  return parseResponse(response);
}

export async function fetchPlanDetail(sessionId: string): Promise<PlanDetail> {
  const response = await fetch(`/api/plans/${sessionId}`);
  return parseResponse(response);
}

async function parseResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    const text = await response.text();
    // FastAPI 错误通常包在 detail 中。只展示可读说明，不把验证对象或整页 HTML 当提示。
    const fallback = `请求未完成（${response.status}），请稍后重试`;
    let description = fallback;
    try {
      const body: unknown = JSON.parse(text);
      if (body && typeof body === "object" && "detail" in body && typeof body.detail === "string") {
        description = body.detail.trim() || fallback;
      }
    } catch {
      if (text.length < 180 && !text.includes("<")) description = text.trim() || fallback;
    }
    throw new Error(description);
  }
  return response.json() as Promise<T>;
}

/** 暂停和恢复都只操作原任务，不走发消息接口，也不重新发送模型凭据或用户草稿。 */
export async function controlPlanning(session: string, message: string, token: string, resume: boolean) {
  const base = "/api/agent/sessions/" + encodeURIComponent(session);
  const version = encodeURIComponent(token);
  const path = resume ? "/resume/" + version : "/pause/" + encodeURIComponent(message) + "?token=" + version;
  const response = await fetch(base + path, {method: "POST"});
  return parseResponse<ControlEvent>(response);
}
