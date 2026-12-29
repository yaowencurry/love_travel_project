import { DailyGuide } from "./DailyGuide";
import { ForecastInfo } from "./ForecastInfo";
import { useState } from "react";
import { CalendarOutlined, CloudOutlined, EditOutlined, ExportOutlined, RightOutlined } from "@ant-design/icons";
import { dayForecast, dayStamp } from "../selectors/tripArtifacts";
import type { AgentSession } from "../types";

const periods = [["morning","上午"],["afternoon","下午"],["evening","晚上"]] as const;

/** 日序和日期独立计算，跨月、跨年也能与当地预报对应。切换日期不改变当前会话或原日程。 */
export function TripCard({session,title,edit,open,busy}:{
  busy:boolean;session:AgentSession;title:string;edit:(slot:string)=>void;open:()=>void;
}) {
  const [selected,select]=useState<number>();
  const snapshot=session.snapshots.at(-1);
  const days=snapshot?.itinerary ?? [];
  const dates=snapshot?.temporal_context?.date_range;
  const day=days.find(d=>d.day===selected) ?? days[0];
  const date=day && dayStamp(dates?.start,day.day);
  const forecast=dayForecast(snapshot?.weather_context,date);
  return <section className="trip-sheet" aria-label="逐日行程卡">
    <header>
      <div><h2>{title}</h2><small><CalendarOutlined/> {dates ? dates.start+" 至 "+dates.end : "日期待定"} · {days.length} 天</small></div>
      <button type="button" aria-label="打开行程" disabled={busy} onClick={open}>打开行程 <RightOutlined/></button>
    </header>
    {day && <>
      <nav aria-label="按天查看">{days.map(d=>
        <button type="button" key={d.day} aria-pressed={day.day===d.day}
          onClick={event=>{select(d.day);event.currentTarget.scrollIntoView({block:"nearest",inline:"nearest"});}}>
          第 {d.day} 天 <span>{dayStamp(dates?.start,d.day).slice(5).replace("-","/")}</span>
        </button>)}</nav>
      <div className="trip-sheet-body" aria-live="polite">
        <h3>{day.title || "第 "+day.day+" 天"}</h3>
        {forecast && <div className="trip-forecast"><CloudOutlined/> {forecast.city || snapshot?.weather_context?.destination} · {forecast.advice} <ForecastInfo/></div>}
        {periods.map(([key,label])=>{
          const slot=forecast?.windows.find(w=>w.period===label);
          return <button key={key} disabled={busy} className="trip-slot" type="button" aria-label={`调整第${day.day}天${label}`} onClick={()=>edit(day.day+"/"+key)}>
            <span><b>{label}</b>{slot && <small>{slot.condition} · {slot.low}～{slot.high}℃{slot.rain_percent!=null && " · 降水 "+slot.rain_percent+"%"}</small>}</span>
            <span>{day[key] || "添加安排"}</span><EditOutlined/>
          </button>;
        })}
        {snapshot && <DailyGuide key={day.day} snapshot={snapshot} day={day} date={date} records={session.reservations ?? []}/>}
      </div>
    </>}
    <footer><span>{busy?"正在同步行程…":"点击时段可调整安排"}</span>
      <a href={`/api/plans/${encodeURIComponent(session.id)}/export`} download><ExportOutlined/> 导出行程</a>
    </footer>
  </section>;
}
