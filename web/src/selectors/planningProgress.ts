import { toolHint } from "./tripArtifacts.ts";
import type { AgentEvent, AgentStage, ReasoningEvent } from "../types";

/** 显示已有事件中的实际依据。工具未接入时不展示底层命令、安装提示或错误栈。 */
const toolLabels: Record<string, string> = {
  time_resolve: "日期", holiday_check: "客流", weather_check: "天气", poi_resolve: "地点",
  dianping_search: "大众点评", agent_reach_search: "联网攻略", xhs_cli_search: "小红书", xhs_http_search: "小红书",
  xhs_mcp_search: "小红书", quote_transport: "交通报价", quote_hotels: "住宿报价",
  quote_attractions: "门票报价", optimize_budget: "预算", plan_evaluate: "方案比较",
};

const goals: Partial<Record<AgentStage, string>> = {
  requirements_review: "梳理出行日期、人数和预算",
  plan_draft: "安排每天的路线和停留时间",
  budget_tradeoff: "比较各项费用和预算余量",
  final_confirmation: "核对行程和待确认事项",
};

export type ReasoningRun = Pick<ReasoningEvent["data"], "stage" | "text" | "state" | "run_id">;

/** 仅排版已拼接的纯文本。兼容跨片段的换行，保留段内列表和缩进，空行间距交给样式控制。 */
export function reasoningParagraphs(text: string): string[] {
  return text.replace(/\r\n?/g, "\n").split(/\n(?:[ \t]*\n)+/).filter(part => part.trim());
}

/** 限定会话与轮次。心跳仅表示模型仍在响应，不能把它当作新的思考步骤。 */
export function planningProgress(events: AgentEvent[], sessionId: string, stage: AgentStage) {
  const runs = new Map<string, ReasoningRun>();
  const revisions:string[]=[];

  const evidence = new Map<string, string>();
  let active: ReasoningRun | undefined;
  let startedAt = "";
  let controlId = "";
  let pausedAt = "";
  let pausedMs = 0;
  let changedAt = "";
  let goal = goals[stage] ?? "整理行程";
  let nextStep = "";
  let step = "正在整理旅行要求";
  for (const event of events) {
    if (event.session_id !== sessionId) continue;
    switch (event.event) {
      case "agent.stage":
        startedAt = event.created_at;
        changedAt = startedAt;
        controlId = event.data.control_id ?? "";
        pausedAt = "";
        pausedMs = 0;
        goal = goals[event.data.stage] ?? "整理行程";
        step = "正在整理旅行要求";
        active = undefined;
        nextStep="";
        revisions.length=0;

        evidence.clear();
        break;
      case "agent.control": {
        // POST 返回和 SSE 回放可能重复到达。按服务端 UTC 时间忽略过期控制，不清空已有思考和工具结果。
        if (event.created_at <= changedAt || event.data.token === controlId) break;
        changedAt = event.created_at;
        controlId = event.data.token;
        if (event.data.state === "paused") {
          pausedAt ||= event.created_at;
        } else if (pausedAt) {
          pausedMs += Math.max(0, Date.parse(event.created_at) - Date.parse(pausedAt));
          pausedAt = "";
        }
        break;
      }
      case "agent.plan":
        nextStep=event.data.next_step;
        if(event.data.goal)goal=event.data.goal;
        break;
      case "agent.tool": {
        const label = toolLabels[event.data.tool];
        if (label) evidence.set(label, toolHint(event.data));
        break;
      }
      case "agent.progress":
        // 心跳不是思考内容，已有输出或正在复核时不覆盖当前活动。
        if (!active && event.data.status==="running" && step!=="正在复核方案细节")
          step="正在生成方案";
        break;
      case "agent.thinking":
        if (event.data.phase === "context") step = "正在分析行程条件";
        if (event.data.phase === "loop_refine") {
          step = "正在复核方案细节";
          revisions.push(event.data.summary);
          nextStep = event.data.summary;
          goal = event.data.iteration ? "第 "+event.data.iteration+" 次规划 · "+event.data.title : event.data.title;
          active=undefined;
        }
        break;
      case "agent.reasoning": {
        // 仅更新本次计算创建的对象。相邻的两次模型请求不能拼成同一段文字。
        const data = event.data;
        const run = runs.get(data.run_id) ?? { ...data, text: "" };
        run.text += data.text;
        run.state = data.state;
        runs.set(data.run_id, run);
        active = run;
        // 截断只限制可展示的文字。主状态描述任务，展示限制放在展开后的记录末尾。
        step = data.state === "truncated" ? "等待规划结果" : data.state === "finished" ? "正在整理结果" : "正在思考";
        break;
      }
    }
  }
  return { revisions, goal, nextStep, step: pausedAt ? "已暂停" : step, startedAt, pausedAt, pausedMs, controlId,
    evidence: [...evidence.entries()], active, runs: [...runs.values()] };
}
