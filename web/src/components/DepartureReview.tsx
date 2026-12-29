import type { AgentSnapshot } from "../types";
import { Button } from "antd";
import { useEffect, useRef, useState } from "react";
import { departureText, localTime, reportTitle, type DepartureAction, type DepartureReport } from "../departure";
import { downloadText } from "../downloadText";
import { WeatherDetails } from "./WeatherDetails";

/** 页面只回读后台版本。服务端负责调度，即使离开页面也能按期执行。 */
export function DepartureReview({ sessionId, snapshot }: { sessionId: string; snapshot: AgentSnapshot | null }) {
  // 仅在停稳且有分日草案和出发日期时订阅。换会话或改期时旧组件随 key 一同销毁。
  if (!snapshot?.itinerary.length || !snapshot.temporal_context?.date_range) return null;
  return <DeparturePanel sessionId={sessionId}/>;
}

function DeparturePanel({ sessionId }: { sessionId: string }) {
  const [report, setReport] = useState<DepartureReport | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const active = useRef<AbortController | null>(null);

  async function load(action: DepartureAction) {
    if (active.current) return;
    const request = new AbortController();
    active.current = request;
    setError(false);
    setBusy(action !== "read");
    try {
      const response = await fetch("/api/plans/" + encodeURIComponent(sessionId) + "/departure", {
        ...(action === "read" ? {} : {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({action}),
        }),
        cache: "no-store", signal: request.signal,
      });
      if (!response.ok) throw new Error("暂未取得复查结果");
      const result: DepartureReport | null = await response.json();
      if (!request.signal.aborted) setReport(result);
    } catch {
      if (!request.signal.aborted) setError(true);
    } finally {
      if (active.current === request) {
        active.current = null;
        setBusy(false);
      }
    }
  }
  useEffect(() => {
    void load("read");
    const refresh = () => { if (!document.hidden) void load("read"); };
    const timer = window.setInterval(refresh, 60000);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      active.current?.abort();
      active.current = null;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [sessionId]);

  if (!report && !error) return null;
  const changes = report?.revision.changes ?? [];
  return <details className="trip-weather departure-review">
    <summary>出发前天气 · {error ? "读取失败" : report && reportTitle(report)}</summary>
    {error && <p role="alert">暂时无法获取最新版本。<Button size="small" onClick={() => void load("read")}>重新读取</Button></p>}
    {report && <>
      <small>出发前 72 小时内每 6 小时复查，出发前 2 小时再查一次。关掉页面也会执行。仅生成天气版，原行程和订单不变。</small>
      <p>出发基准 {localTime(report.departure)}
        {report.checked_at && " · 上次复查 " + localTime(report.checked_at)}
        {report.next_check && " · 计划复查 " + localTime(report.next_check)}（北京时间）</p>
      {report.status !== "ended" && report.status !== "blocked" && <div className="departure-actions">
        {report.enabled && <Button size="small" loading={busy} onClick={() => void load("run")}>立即复查</Button>}
        <Button size="small" disabled={busy} onClick={() => void load(report.enabled ? "pause" : "resume")}>
          {report.enabled ? "关闭改排，恢复原版" : "开启自动改排"}
        </Button>
      </div>}
      {busy && <p role="status">正在更新出发前安排…</p>}
      {report.revision.notices.map((notice,i) => <p key={i}>{notice}</p>)}
      {!!changes.length && <>
        <h4>天气版日程</h4>
        {report.revision.itinerary.map(day => <div key={day.day} className="departure-day">
          <strong>第{day.day}天 · {day.title}</strong>
          {([["上午",day.morning],["下午",day.afternoon],["晚上",day.evening]] as const).map(([time,text]) => {
            const change = changes.find(item => item.day === day.day && item.period === time);
            return <div key={time}><b>{time}</b>　{text}
              {change && <small>{change.reason}。原安排为{change.before}</small>}
            </div>;
          })}
        </div>)}
        <Button size="small" onClick={() => downloadText("出发前天气版.txt",departureText(report))}>下载天气版</Button>
      </>}
      {report.weather && <WeatherDetails weather={report.weather}/>}
    </>}
  </details>;
}
