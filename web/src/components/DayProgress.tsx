import { useState } from "react";
import { VisitLog } from "./VisitLog";
import type { AgentSession, DayPlan } from "../types";

/** 手动记录实际参加的活动。只在本机保存，不要求位置权限，也不改动分享内容。 */
export function DayProgress({session, day, date}: {session: AgentSession; day: DayPlan; date?: string}) {
  const storage = `travel:progress:${session.id}:${day.day}`;
  const [saved, setSaved] = useState(true);
  const [marks, setMarks] = useState<string[]>(() => {
    try {
      const data: unknown = JSON.parse(localStorage.getItem(storage) ?? "[]");
      return Array.isArray(data) ? data.filter(value => typeof value === "string") : [];
    } catch {
      return [];
    }
  });
  // 日期、活动或地点变化时，原时段的勾选不能算给新安排。改标题不影响已有进度。
  const activities = (["morning", "afternoon", "evening"] as const).flatMap(period => {
    const slot = `${day.day}/${period}`;
    const place = session.slot_places?.[slot];
    const stops = session.imported_stops?.[slot]?.map(stop => stop.poi_id);
    const text = day[period]?.trim() || place?.name;
    if (!text) return [];
    const id = JSON.stringify([date, period, text, place?.name, place?.lat, place?.lon, stops]);
    return [{id, text, label: {morning:"上午", afternoon:"下午", evening:"晚上"}[period]}];
  });
  const checked = activities.filter(item => marks.includes(item.id)).map(item => item.id);
  // 旧版完成记录仍沿用活动指纹。跳过使用独立前缀，在同一次本机写入中保证两种状态互斥。
  const skipped = activities.filter(item=>marks.includes(`skip:${item.id}`)).map(item=>`skip:${item.id}`);
  if (!activities.length) return null;
  function toggle(id: string, done: boolean, skip=false) {
    // 仅保留当前日程中有效的记录，全部取消时移除本机数据。
    const next = [...checked,...skipped].filter(mark=>mark!==id && mark!==`skip:${id}`);
    if (done) next.push(skip ? `skip:${id}` : id);
    setMarks(next);
    try {
      if (next.length) localStorage.setItem(storage, JSON.stringify(next));
      else localStorage.removeItem(storage);
      setSaved(true);
    } catch {
      setSaved(false);
    }
  }
  return <details>
    <summary>今日打卡 · {checked.length} / {activities.length}{skipped.length>0 && ` · 跳过 ${skipped.length}`}</summary>
    <div className="meta-line">{saved ? "仅在本机记录，不采集位置。" : "本机无法保存，离开后进度可能丢失。"}</div>
    {activities.map(({id, label, text}) => <div key={id} style={{overflowWrap:"anywhere"}}>
      <label><input type="checkbox" aria-label={`${label}已完成`} checked={checked.includes(id)}
        onChange={event => toggle(id, event.target.checked)}/> {label} · {text}</label>
      <label className="meta-line"><input type="checkbox" aria-label={`${label}跳过`} checked={skipped.includes(`skip:${id}`)}
        onChange={event=>toggle(id,event.target.checked,true)}/>跳过</label>
    </div>)}
    <VisitLog storage={storage} date={date} activities={activities}/>
  </details>;
}
