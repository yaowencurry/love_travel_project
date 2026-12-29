import { controlPlanning } from "../api";
import type { ControlEvent } from "../types";
import { BulbOutlined, DownOutlined, PauseOutlined, CaretRightOutlined } from "@ant-design/icons";
import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { reasoningParagraphs, type ReasoningRun, type planningProgress } from "../selectors/planningProgress";
import "./planningProgress.css";

type View = ReturnType<typeof planningProgress>;

/** 只计算实际规划时长，暂停时冻结计时，刷新后仍扣除同一阶段内的所有暂停区间。 */
function Elapsed({ startedAt, pausedAt, pausedMs }: Pick<View, "startedAt" | "pausedAt" | "pausedMs">) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (pausedAt) return;
    setNow(Date.now());
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [pausedAt]);
  const elapsed = Math.floor(((pausedAt ? Date.parse(pausedAt) : now) - Date.parse(startedAt) - pausedMs) / 1000);
  return Number.isFinite(elapsed) && elapsed >= 0 ? <small>{elapsed>=60?Math.floor(elapsed/60)+" 分 ":""}{elapsed%60} 秒</small> : null;
}

/** 只渲染纯文本。用户向上回看时暂停跟随，滚回底部时恢复；不移动整个页面。 */
function ReasoningText({ run, live = false }: { run: ReasoningRun; live?: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  const [paused, setPaused] = useState(false);
  const follow = useRef(true);
  useLayoutEffect(() => {
    const node = box.current;
    if (live && node && follow.current) node.scrollTop = node.scrollHeight;
  }, [live, run.text]);
  return <><div role="region" aria-label="规划思考内容" ref={box} className="reasoning-text" tabIndex={0} onScroll={({currentTarget: node}) => {
    follow.current = node.scrollHeight - node.scrollTop - node.clientHeight < 24;
    // 只有上方确实还有内容时才淡出被裁切的首行。滚回开头时恢复完整对比度。
    node.toggleAttribute("data-scrolled", node.scrollTop > 8);
    if (live) setPaused(!follow.current);
  }}>
    {/* 段落只会随事件在末尾增加，使用位置作键，追加文字时保留已有节点和选区。 */}
    {reasoningParagraphs(run.text).map((paragraph, index) => <p key={index}>{paragraph}</p>)}
    {run.state === "truncated" && <small>已达到展示上限，后续内容未保存。</small>}
  </div>
    {live&&paused&&<button type="button" className="reasoning-latest" onClick={()=>{
      const node=box.current;
      if(node){node.scrollTop=node.scrollHeight;node.focus({preventScroll:true});}
      follow.current=true;
      setPaused(false);
    }}><DownOutlined aria-hidden />回到最新</button>}
  </>;
}

type ProgressProps = {
  view: View;
  disconnected: boolean;
  session: string;
  message?: string;
  onControl: (event: ControlEvent) => void;
};

/** 暂停和恢复共用按钮，保留已有阅读位置。只在服务器确认状态后切换操作。 */
export function PlanningProgress({ view, session, message, disconnected, onControl }: ProgressProps) {
  const paused = !!view.pausedAt;
  const action = paused ? "恢复" : "暂停";
  const [busy, setBusy] = useState("");
  const [failed, setFailed] = useState("");
  async function togglePlanning() {
    if (!message || busy || !view.controlId) return;
    setBusy(action);
    setFailed("");
    try {
      onControl(await controlPlanning(session, message, view.controlId, paused));
    } catch {
      // 如果订阅已收到新状态，只是 HTTP 响应丢失，不把错误提示留给下一个操作。
      setFailed(view.controlId);
    } finally {
      setBusy("");
    }
  }
  const [all,expand]=useState(false);
  const [showSteps, setShowSteps] = useState(false);
  const [showText, setShowText] = useState(false);
  const panelId = useId();
  const run = view.active?.text.trim() ? view.active : undefined;
  const streaming = run?.state === "streaming" && !disconnected && !paused;
  return <section className="active-stage live-planning" aria-label="实时规划进度">
    <div className="live-heading">
      {run && <button type="button" className="reasoning-toggle" aria-label={streaming ? "思考中，规划思考过程" : "规划思考过程"}
        aria-expanded={showText} aria-controls={panelId} onClick={() => setShowText(open => !open)}>
        <BulbOutlined className={streaming ? "thinking-bulb" : undefined} aria-hidden />
        {streaming ? "思考中" : "思考过程"}
        <DownOutlined className="reasoning-chevron" aria-hidden />
      </button>}
      <div className="live-status">
        {!run && !disconnected && !paused && <span className="stage-dot running" aria-hidden="true" />}
        <span role="status" className={streaming ? "thinking-label" : undefined}>{view.step}</span>
        <Elapsed key={view.startedAt} startedAt={view.startedAt} pausedAt={view.pausedAt} pausedMs={view.pausedMs} />
      </div>
      <div className="live-actions">
        <button type="button" aria-expanded={showSteps} onClick={() => setShowSteps(open => !open)}>
          {showSteps ? "收起步骤" : "展开步骤"}
        </button>
        {message && view.controlId && <button type="button" className={paused ? "resume-planning" : undefined}
          aria-label={busy ? busy + "中" : action + "规划"} disabled={!!busy}
          onKeyDown={event => {
            // 按住回车或空格不应在服务器回包后连续切换暂停和恢复。
            if (event.repeat && (event.key === "Enter" || event.key === " ")) event.preventDefault();
          }}
          onClick={event => { if (event.detail <= 1) void togglePlanning(); }}>
          {paused ? <CaretRightOutlined aria-hidden /> : <PauseOutlined aria-hidden />}
          {busy ? busy + "中…" : action}
        </button>}
      </div>
    </div>
    {failed && failed === view.controlId && <small role="alert">{action}失败，请核对进度后重试</small>}
    {disconnected && <small role="status">进度连接中断，正在尝试重连</small>}
    {run && <div className="live-reasoning" id={panelId} hidden={!showText}>
      {showText && <ReasoningText key={run.run_id} run={run} live />}
    </div>}
    {showSteps && <div className="live-steps">
      <div>{view.goal}</div>
      {view.nextStep&&<div><span>下一步</span>{view.nextStep}</div>}
      {view.evidence.slice(all?0:-2).map(([label, text]) =>
        <div key={label}><span>{label}</span>{text}</div>)}
      {view.evidence.length>2&&<button type="button" aria-expanded={all} onClick={()=>expand(!all)}>
        {all?"仅看最近两条":"查看全部 "+view.evidence.length+" 条依据"}
      </button>}
    </div>}

  </section>;
}

/** 回放保留每轮记录，旧行程没有推理事件时不占空间。处理结束后默认收起。 */
export function ReasoningHistory({ runs, labels }: {
  runs: ReasoningRun[];
  labels: Record<ReasoningRun["stage"], string>;
}) {
  if (!runs.length) return null;
  return <details className="reasoning-history">
    <summary>规划思考过程 · {runs.length} 次</summary>
    {runs.map((run, index) => <details key={run.run_id}>
      <summary>第 {index + 1} 次 · {labels[run.stage]}</summary>
      <ReasoningText run={run} />
    </details>)}
  </details>;
}
