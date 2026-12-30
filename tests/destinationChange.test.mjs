import test from "node:test";
import assert from "node:assert/strict";
import { applyAgentEvent, awaitingDestination } from "../web/src/hooks/useAgentEvents.ts";
import { deriveTaskTitle } from "../web/src/selectors/agentSelectors.ts";
import { afterAcknowledgement } from "../web/src/selectors/replySync.ts";

// UI-DEST-01：第一次选址已查天气，改口时 HTTP 回包仍带旧需求，最终目的地由完成事件给出。
const message = { id: "second", role: "user", content: "安吉吧" };
const request = { origin: "杭州", destination: "千岛湖", days: 2, travelers: 2, budget_cny: 1800, interests: [], confirmed: false };
const queued = { id: "trip", stage: "requirements_review", messages: [message], snapshots: [], trip_request: request };
const completed = { session_id: "trip", event: "agent.completed", created_at: "2026-12-30T01:00:00Z",
  data: { itinerary: { destination: "安吉" } } };

test("UI-DEST-01 改口后卡片、详情和地图同用最终目的地，迟到的提交回包也能续接", () => {
  // 两种到达顺序均经由同一个事件处理器，旧请求还可能被历史界面引用，不能原地修改。
  const incoming = [{ session_id: "trip", event: "agent.message", data: message }, completed];
  for (const session of [applyAgentEvent(queued, completed), afterAcknowledgement(queued, incoming).reduce(applyAgentEvent, queued)]) {
    assert.equal(deriveTaskTitle(session), "杭州 → 安吉 2 天");
    assert.deepEqual(session.trip_request, { ...request, destination: "安吉" });
    assert.equal(session.result, completed.data);
  }
  assert.equal(request.destination, "千岛湖");
});

test("UI-DEST-02 旧事件缺地点、其他会话和读档重放都不能覆盖已有目的地", () => {
  // 不从文案猜地点，也不在缺失出发地和人数时拼凑一份新的出行需求。
  for (const data of [{}, { itinerary: { destination: "  " } }, { itinerary: { destination: null } }]) {
    assert.equal(applyAgentEvent(queued, { ...completed, data }).trip_request, request);
  }
  assert.equal(applyAgentEvent({ ...queued, trip_request: null }, completed).trip_request, null);
  assert.equal(applyAgentEvent(queued, { ...completed, session_id: "other" }), queued);
  const saved = { ...queued, events: [completed] };
  assert.equal(applyAgentEvent(saved, completed), saved);
  assert.equal(deriveTaskTitle(applyAgentEvent({ ...queued, display_name: "周末出游" }, completed)), "周末出游");
});

import { destinationEvents, currentTools } from "../web/src/selectors/tripArtifacts.ts";

// UI-DEST-03：新行程尚未完成时，旧版只留作历史，当前地图、天气、餐饮和攻略不得继续引用旧地点。
test("UI-DEST-03 换址确认即切换行程和工具，重放旧消息不能覆盖最新选择", () => {
  const change = { event: "agent.destination_changed", session_id: queued.id, data: {
    message_id: message.id, previous: ["苏州"], snapshot_count: 1,
    destination: "无锡", request: { ...request, destination: "无锡" },
  } };
  const before = { ...queued, trip_request: { ...request, destination: "苏州" },
    snapshots: [{ stage: "completed", itinerary: [{ title: "旧版" }] }], result: { summary: "旧版" } };
  const switched = applyAgentEvent(before, change);
  assert.equal(deriveTaskTitle(switched), "杭州 → 无锡 2 天");
  assert.equal(switched.result, null);
  assert.equal(switched.snapshots[0].itinerary[0].title, "旧版");
  assert.equal(awaitingDestination(switched), true);
  const next = applyAgentEvent(switched, { event: "agent.snapshot", session_id: queued.id,
    data: { stage: "plan_draft", itinerary: [{ title: "无锡" }] } });
  assert.equal(awaitingDestination(next), false);
  const newer = { ...switched, messages: [...switched.messages, { ...message, id: "third" }] };
  assert.equal(applyAgentEvent(newer, change), newer);
  const tools = ["weather_check", "dianping_search", "agent_reach_search", "xhs_http_search"].map(tool =>
    ({ event: "agent.tool", session_id: queued.id, data: { tool, weather_context: { destination: "苏州" } } }));
  assert.equal(destinationEvents(tools, queued.id).length, 4);
  assert.deepEqual(currentTools(destinationEvents([...tools, change], queued.id), queued.id), {});
  const latest = { ...tools[0], data: { tool: "weather_check", weather_context: { destination: "无锡" } } };
  assert.deepEqual(destinationEvents([...tools, change, latest, { ...change, session_id: "other" }], queued.id), [latest]);
});
