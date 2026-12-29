import type { AgentEvent, AgentSession } from "../types";

/** 提交时 HTTP 返回的是任务刚入队的快照。只续接对应用户消息之后的推送，
 * 不能重放旧问题，也不能让晚到的响应抹掉新一轮已显示的回答。 */
export function afterAcknowledgement(response: AgentSession, incoming: AgentEvent[]) {
  const lastUser = response.messages.filter(message => message.role === "user").at(-1);
  if (!lastUser) return [];
  const index = incoming.findIndex(event => event.session_id === response.id &&
    event.event === "agent.message" && event.data.id === lastUser.id);
  if (index < 0) return [];
  return incoming.slice(index + 1).filter(event => event.session_id === response.id);
}
