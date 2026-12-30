import { AppearanceMenu } from "./theme/AppearanceMenu";
import { PreviousTrip } from "./components/PreviousTrip";
import { PersonalCenter } from "./components/PersonalCenter";
import { DepartureReview } from "./components/DepartureReview";
import {ComposerTools} from "./basis/ComposerTools";
import {DraftLens} from "./insights/DraftLens";
import { ComparisonDrawer } from "./components/PlanComparison";
import { TravelResult } from "./components/TravelResult";
import { OriginCity } from "./components/OriginCity";
import { TripTools } from "./components/TripTools";
import { useThreadScroll } from "./hooks/useThreadScroll";
import { useEffect, useMemo, useState } from "react";
import { App as AntApp, Alert, Button, Drawer, Input, Modal, Space, Typography } from "antd";
import { ArrowUpOutlined, ArrowDownOutlined, EyeOutlined, MenuFoldOutlined, MenuUnfoldOutlined } from "@ant-design/icons";
import { ArtifactDrawer } from "./components/ArtifactDrawer";
import { MessageList, WorkTraceBlock } from "./components/ConversationStream";
import { DecisionCard } from "./components/DecisionCard";
import { festivalHint } from "./selectors/springFestival";
import { PlanBlockStream } from "./components/PlanBlockStream";
import { TravelSidebar } from "./components/TravelSidebar";
import { preferenceKey, normalizeDecisionItems, type DecisionAnswer } from "./decisionMessage";
import { draftKey, readDraft } from "./decisionDraft";
import { useAgentSession } from "./hooks/useAgentSession";
import { buildDeliverySummary, deriveTaskTitle, stageLabels } from "./selectors/agentSelectors";
import type { KeyboardEvent } from "react";
import "./styles.css";
import "./workspace.css";
import { PlanningProgress, ReasoningHistory } from "./components/PlanningProgress";
import { planningProgress } from "./selectors/planningProgress";
import "./thread.css";
import "./questions.css";
const { Title } = Typography;
const { TextArea } = Input;
export default function App() {
  const { message: toast } = AntApp.useApp();
  const agent = useAgentSession((message) => toast.error(message));
  const [compact,collapse]=useState(false);
  const [history,showHistory]=useState(false);
  const last=agent.session?.messages.at(-1);
  const scroll=useThreadScroll(agent.activeSessionId,last?.id,last?.role==="user");
  const [decisionAnswers, setDecisionAnswers] = useState<Record<string, DecisionAnswer>>({});
  const [comparing, setComparing] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [manualCopy, setManualCopy] = useState<string | null>(null);
  const taskTitle = useMemo(() => {
    // 新建时先给短标题。服务端识别路线后直接沿用侧栏标题，避免整段提问重复占据顶栏。
    const current = agent.session;
    if (current?.trip_request || current?.display_name) return deriveTaskTitle(current);
    // 换址后还缺日期或人数时，侧栏可能仍是旧请求。不要把旧地名当作新规划的标题。
    const update = current?.destination_update;
    if (update) return update.destination || "重新选择目的地";
    const title = agent.recentPlans.find(plan => plan.id === current?.id)?.title || deriveTaskTitle(current);
    const characters = Array.from(title);
    return characters.length > 22 ? characters.slice(0, 22).join("") + "…" : title;
  }, [agent.session, agent.recentPlans]);

  async function copySummary() {
    const summary = buildDeliverySummary(agent.session, agent.latestSnapshot);
    try {
      await navigator.clipboard.writeText(summary);
      toast.success("已复制方案摘要");
    } catch {
      // 无权限时提供可选中的原文，不再尝试绕过浏览器授权。
      toast.error("无法写入剪贴板，请手动复制摘要");
      setManualCopy(summary);
    }
  }

  function submitOnEnter(event: KeyboardEvent<HTMLTextAreaElement>, submit: () => void) {
    if (event.nativeEvent.isComposing || event.shiftKey || event.metaKey || event.ctrlKey || event.altKey) {
      return;
    }
    if (event.key === "Enter") {
      event.preventDefault();
      if (!event.repeat) submit();
    }
  }

  function handleNewPlan() {
    setDecisionAnswers({});
    setDrawerOpen(false);
    showHistory(false);
    agent.newPlan();
    // 只响应主动新建，首次访问或后退时不抢焦点、不主动唤起手机键盘。
    requestAnimationFrame(()=>document.querySelector<HTMLTextAreaElement>(".landing .codex-composer textarea")?.focus());
  }

  function handleOpenPlan(sessionId: string) {
    // 重新点当前行程无需重载。跨行程的回答由 decisionKey 在详情成功切换时恢复。
    if (sessionId === agent.activeSessionId && !agent.loading) return;
    setDrawerOpen(false);
    showHistory(false);
    void agent.loadPlan(sessionId);
  }

  // 浏览器前进或后退同样可能切换会话，不把上个行程的详情浮层留在新对话上。
  useEffect(() => {
    setDrawerOpen(false);
    showHistory(false);
    setManualCopy(null);
  }, [agent.activeSessionId]);

  const decisionKey = agent.session && agent.pendingDecision
    ? draftKey(agent.session.id, agent.pendingDecision.id) : "";
  useEffect(() => {
    // 切换确认卡时也要隔离答案，同一行程的不同问题可能重用题号。
    setComparing(false);
    const items = agent.pendingDecision ? normalizeDecisionItems(agent.pendingDecision) : [];
    const ids = [...items.map(item => item.id), preferenceKey(items)];
    setDecisionAnswers(decisionKey ? readDraft(decisionKey, ids) : {});
  }, [decisionKey]);
  // 重试只唤醒原任务，沿用原请求凭据，不重新传递密钥。
  const latestRunEvent = agent.events.filter(e => ["agent.progress","agent.thinking","agent.stage","agent.completed","agent.error","agent.decision_required"].includes(e.event)).at(-1);
  const retryEvent = latestRunEvent?.event === "agent.progress" && latestRunEvent.data.retry_id ? latestRunEvent : null;
  async function retryStep() {
    if (!retryEvent || !agent.session) return;
    try {
      const response = await fetch(`/api/agent/sessions/${agent.session.id}/retry/${retryEvent.data.retry_id}`, {method:"POST"});
      if (!response.ok) throw new Error("当前步骤已结束或已开始重试");
    } catch (error) { toast.error(error instanceof Error ? error.message : "重试失败"); }
  }
  const completed = agent.session?.stage === "completed";
  // 只展示当前行程和当前阶段的增量；旧轮次统一保留在对话记录中。
  const progress = useMemo(() => planningProgress(
    agent.events, agent.activeSessionId ?? "", agent.session?.stage ?? "requirements_review",
  ), [agent.events, agent.activeSessionId, agent.session?.stage]);
  // 只复用用户首次输入的原文。没有历史对话的副本不从行程正文猜测原始要求。
  const initialRequest = completed
    ? agent.session?.messages.find(message => message.role === "user" && message.content.trim())?.content
    : undefined;
  // 涉及订单的确认仍仅走决策输入；普通追问保留在同一会话。
  const pending=agent.pendingDecision;
  const session=agent.session;
  // 仅从当前会话的用户消息提取春节建议，切换行程时不沿用旧草稿。
  const festival = useMemo(() => pending && session ? festivalHint(session.messages) : undefined, [pending, session]);
  // 仅让本轮草案的候选进入当前回答，旧消息不会指向后来生成的方案。
  const candidates = pending?.stage === "plan_draft" && agent.latestSnapshot?.stage === pending.stage
    ? agent.latestSnapshot.candidate_plans : [];
  const preference = preferenceKey(pending ? normalizeDecisionItems(pending) : []);
  const selectedPlan = candidates.find(plan => plan.id === decisionAnswers[preference]?.selected);
  const live=session&&!completed&&!pending&&!retryEvent&&session.stage!=="error";
  const state=completed?"已完成":pending?"等你选择":retryEvent?"等待重试":live?(progress.pausedAt?"已暂停":"规划中"):"已中断";
  // 跳到底部的操作占用现有工具栏，不覆盖手机正文，也不挤压阅读区。
  const latestButton = scroll.away && session ?
    <Button className="to-latest" size="small" type="text" aria-label="回到最新消息" title="回到最新消息"
      icon={<ArrowDownOutlined/>} onClick={scroll.bottom}/> : null;
  const entry=session?agent.advice:agent.input;
  function send(){
    if(agent.loading||!entry.trim())return;
    if(session)void agent.submit(entry);
    else void agent.start();
  }
  return (
    <div className={"travel-layout thread-app "+(!session?"landing":completed?"delivered":"planning")+(compact?" compact":"")}>
      <TravelSidebar stageLabels={stageLabels} plans={agent.recentPlans} loading={agent.recentLoading}
        activeSessionId={agent.activeSessionId} onNewPlan={handleNewPlan} onOpenPlan={handleOpenPlan}/>
      <div className="codex-shell">
        <header className="codex-topbar">
          <div className="topbar-main">
            <Button className="toggle-rail" type="text" aria-label={compact?"展开侧栏":"收起侧栏"} aria-expanded={!compact}
              icon={compact?<MenuUnfoldOutlined/>:<MenuFoldOutlined/>} onClick={()=>collapse(!compact)}/>
            {session&&<Title level={3} title={taskTitle}>{taskTitle}</Title>}
          </div>
          {!session&&<OriginCity origin={agent.origin} disabled={agent.loading}/>}
          <AppearanceMenu />
          <PersonalCenter sessionId={session?.id}/>
          {session&&<Space className="topbar-actions">
            <span className="stage-pill"><span className={"stage-dot "+(live&&!progress.pausedAt?"running":"done")}/>{state}</span>
            <Button className="artifact-button" type="text" onClick={()=>showHistory(true)}>过程</Button>
            <Button type="text" aria-label="产物" icon={<EyeOutlined/>} onClick={()=>setDrawerOpen(true)}>产物</Button>
          </Space>}
        </header>
        <main ref={scroll.viewport} onScroll={scroll.track} className="conversation-stream">
          <div className="thread-content">
            <MessageList onDraft={fact=>agent.setAdvice([agent.advice,fact].filter(Boolean).join("\n"))} sessionId={session?.id} messages={session?.messages??[]}/>
            {candidates.length > 0 && <Button type="link" className="compare-plans"
              onClick={() => setComparing(true)}>比较 {candidates.length} 个方案 ›</Button>}
            {live&&<PlanningProgress key={session.id} view={progress} disconnected={agent.disconnected} onControl={agent.acceptControl}
              session={session.id} message={session.messages.filter(m=>m.role==="user").at(-1)?.id}/>}
            {session?.stage==="error"&&<Alert type="error" message="规划中断，可在下方修改要求后重试"/>}
            {pending&&progress.revisions.length>0&&<details className="review-note">
              <summary>自动复核记录 · {progress.revisions.length} 次</summary>
              <ol>{progress.revisions.map((text,i)=><li key={i}>{text}</li>)}</ol>
            </details>}
            {!completed&&retryEvent&&<section role="status"><p>{retryEvent.data.message}</p>
              <Button onClick={retryStep}>重试当前步骤</Button>
              {!!agent.latestSnapshot?.itinerary.length&&<Button onClick={()=>setDrawerOpen(true)}>查看已有草案</Button>}
            </section>}
            {!completed && session && <PreviousTrip snapshots={session.snapshots}/>}
            {!live && session && <DepartureReview key={session.id + session.updated_at} sessionId={session.id} snapshot={agent.latestSnapshot}/>}
            {completed&&session&&<TravelResult key={session.id} session={session} title={taskTitle}
              onCopy={id=>{handleOpenPlan(id);void agent.refreshRecentPlans();}}
              onReplan={text=>{handleNewPlan();agent.setInput(text);}}
              onSaved={updated=>{
                if(updated.display_name!==session.display_name)void agent.refreshRecentPlans();
                // 等待抽屉回读时可能已切到其他会话，迟到的请求只更新原行程。
                agent.setSession(current=>current?.id===updated.id?updated:current);
              }}/>}
          </div>
        </main>
        <div className="thread-dock">
          {pending?<DecisionCard latestButton={latestButton} key={decisionKey} storageKey={decisionKey} decision={pending}
            festival={festival} preference={selectedPlan?.title} unsent={agent.advice} changeDraft={agent.setAdvice} onUseUnsent={() => agent.setAdvice("")}
            otherPlans={agent.recentPlans.filter(plan=>plan.id!==session?.id)} answers={decisionAnswers}
            loading={agent.loading} onAnswersChange={setDecisionAnswers} onSubmit={agent.submit}/>:
            <footer className="codex-composer">
              <div className="ask-box">
                <TextArea aria-label={session?"补充规划要求":"旅行要求"} value={entry} disabled={agent.loading&&!session}
                  placeholder={!session?"例如：周六两人从杭州自驾去安吉，当天往返，预算 800 元。":completed?"继续调整，例如把第二天改成室内活动":"补充要求，例如周日改成高铁返程"}
                  variant="borderless" autoSize={{minRows:session?1:2,maxRows:6}}
                  onChange={e=>session?agent.setAdvice(e.target.value):agent.setInput(e.target.value)}
                  onKeyDown={event=>submitOnEnter(event,send)}/>
                <div className="ask-actions">
                  {!session?<TripTools text={entry} change={agent.setInput}/>:<small>{completed?"继续修改本次行程":"可随时补充要求"}</small>}
                  <DraftLens key={session?.id??"home"} text={entry} change={session?agent.setAdvice:agent.setInput} disabled={agent.loading}/>
                  {latestButton}
                  <Button className="send-prompt" aria-label={session?"更新规划要求":"开始规划"} title="发送 · Enter"
                    icon={<ArrowUpOutlined/>} loading={agent.loading} disabled={!entry.trim()} onClick={send}/>
                </div>
              </div>
              <ComposerTools key={session?.id??"home"} home={!session} loading={agent.loading}
                text={entry} change={session?agent.setAdvice:agent.setInput}/>
            </footer>}
        </div>
        <Drawer title="规划过程" width="min(620px,100vw)" open={history} onClose={()=>showHistory(false)}>
          <ReasoningHistory runs={progress.runs} labels={stageLabels}/>
          <WorkTraceBlock events={agent.traceEvents} latestThinkingEvent={agent.latestThinkingEvent}
            onOpenArtifacts={()=>{showHistory(false);setDrawerOpen(true);}}/>
          {!completed&&agent.latestSnapshot&&<details className="draft-preview"><summary>查看当前方案草案</summary>
            <PlanBlockStream sessionId={agent.session?.id} snapshot={agent.latestSnapshot}
              resultReady={agent.session?.stage === "completed"} onOpen={()=>setDrawerOpen(true)} onCopy={copySummary}/>
          </details>}
          {initialRequest&&<details><summary>沿用首次要求重新规划</summary>
            <p>只带入第一条要求，请核对日期。</p><p>{initialRequest}</p>
            <Button onClick={()=>{handleNewPlan();agent.setInput(initialRequest);}}>填入新行程</Button>
          </details>}
        </Drawer>
        <Modal title="手动复制摘要" zIndex={1100} open={manualCopy !== null} onCancel={() => setManualCopy(null)} footer={null}>
          <TextArea aria-label="可复制的方案摘要" readOnly value={manualCopy ?? ""} rows={8} onFocus={event=>event.target.select()}/>
        </Modal>
        <ComparisonDrawer open={comparing && !!candidates.length} close={() => setComparing(false)}
          snapshot={agent.latestSnapshot} selected={selectedPlan?.id}
          choose={plan => {
            if (agent.loading) return;
            setDecisionAnswers(current => ({...current, [preference]: {custom:"", selected:plan.id}}));
            setComparing(false);
          }}/>
      </div>
      {session&&<ArtifactDrawer key={session.id} session={session}
          open={drawerOpen}
          onClose={() => setDrawerOpen(false)}
          snapshot={agent.latestSnapshot}
          events={agent.events} onCopy={copySummary}/>}
    </div>
  );
}
