// 使用 Node 22.18+ 的原生 TypeScript 支持，无需引入前端测试框架。
import assert from "node:assert/strict";
import test from "node:test";
import { planningProgress, reasoningParagraphs } from "../web/src/selectors/planningProgress.ts";

const stage = "requirements_review";
const event = (name, data, session_id = "A") => ({event:name, session_id, created_at:"2026-12-18T10:00:00Z", data});
const delta = (run_id, text, state = "streaming") => event("agent.reasoning", {run_id, text, state, stage});

test("思考区合并跨片段空行，保留列表缩进，原始记录不变", () => {
  const parts = ["上午逛城墙\r", "\n \t\r\n\n下午休息\n  - 可选散步", "\n\n"];
  const result = planningProgress(parts.map(part => delta("a", part)), "A", stage);
  assert.deepEqual(reasoningParagraphs(result.active.text), ["上午逛城墙", "下午休息\n  - 可选散步"]);
  assert.equal(result.runs[0].text, parts.join(""));
  assert.deepEqual(reasoningParagraphs(" \r\n\n "), []);
});

test("心跳不打断展示，按请求拼接，其他行程不可见", () => {
  const events = [event("agent.stage", {stage}), delta("a","一"), event("agent.progress", {tick:1}),
    delta("a","二","finished"), {...delta("b","其他行程"), session_id:"B"}];
  const result = planningProgress(events,"A",stage);
  assert.equal(result.active.text, "一二");
  assert.equal(result.runs.length, 1);
  assert.equal(events[1].data.text, "一");
  assert.equal(planningProgress([...events,delta("c","新请求")],"A",stage).active.text, "新请求");
});

test("换阶段保留回看，清除实时内容和旧依据，不暴露不可用工具的命令", () => {
  const events = [delta("a","前一轮"), event("agent.tool", {tool:"agent_reach_search",status:"degraded",output_summary:"internal"})];
  const result = planningProgress(events,"A",stage);
  assert.doesNotMatch(result.evidence[0][1], /internal/);
  const next = planningProgress([...events,event("agent.stage",{stage:"plan_draft"})],"A","plan_draft");
  assert.equal(next.active, undefined);
  assert.equal(next.runs.length, 1);
  assert.equal(next.evidence.length, 0);
  assert.equal(planningProgress([],"A",stage).runs.length,0);
});

test("恢复沿用已有思考和工具结果，重放旧暂停不能覆盖新状态，计时扣除暂停时长", () => {
  // 固定服务端时间，模拟跨标签暂停两次，并将较早的响应延迟到恢复以后。
  const change = (state, token, seconds) => ({
    ...event("agent.control", {state, token}), created_at:`2026-12-18T10:00:${seconds}Z`,
  });
  const events = [event("agent.stage", {stage, control_id:"start"}), delta("first","已有内容"),
    event("agent.tool", {tool:"weather_check", status:"completed", output_summary:"阴天"}),
    change("paused","one",10)];
  const held = planningProgress(events,"A",stage);
  assert.equal(held.step, "已暂停");
  assert.equal(held.controlId, "one");
  assert.equal(held.pausedAt, events[3].created_at);
  events.push(change("running","two",22), events[3], change("paused","three",25), change("running","four",29));
  const resumed = planningProgress(events,"A",stage);
  assert.equal(resumed.controlId, "four");
  assert.equal(resumed.pausedMs, 16000);
  assert.equal(resumed.pausedAt, "");
  assert.deepEqual(resumed.evidence, held.evidence);
  assert.equal(resumed.active.text, "已有内容");
  const next = planningProgress([...events, {...event("agent.stage", {stage,control_id:"another"}),
    created_at:"2026-12-18T10:01:00Z"}, events[3]],"A",stage);
  assert.equal(next.pausedMs, 0);
  assert.equal(next.controlId, "another");
});

test("PROGRESS-01 展示截断仍在等待，完整保留收到的文字和状态，最终事件可以更新进度", () => {
  // 对应截图的第 15 秒：仅详情告知展示上限。心跳不代表已经生成方案。
  const events = [delta("a","公开摘要"),delta("a","","truncated"),event("agent.progress",{status:"running"})];
  const view = planningProgress(events,"A",stage);
  assert.equal(view.step,"等待规划结果");
  assert.equal(view.active.text,"公开摘要");
  assert.equal(view.active.state,"truncated");
  assert.equal(planningProgress([...events,delta("b","整理","finished")],"A",stage).step,"正在整理结果");
});

test("PROGRESS-02 展开入口同时保留本阶段目标、下一步及公开内容", () => {
  // 页面用 1280、390、320 宽验证点击和键盘展开，暂停失败可重试，恢复不重新建单。
  const plan = {goal:"核对出行日期、人数和预算",next_step:"安排适合孩子的自驾路线"};
  const view = planningProgress([event("agent.plan",plan),delta("one","出行需求已记录。")],"A",stage);
  assert.equal(view.step,"正在思考");
  assert.equal(view.goal,plan.goal);
  assert.equal(view.nextStep,plan.next_step);
  assert.equal(view.active.text,"出行需求已记录。");
});
