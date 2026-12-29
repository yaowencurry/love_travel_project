import { useState } from "react";
import { Button, Input } from "antd";
import type { AgentSession, DateRange, DayPlan } from "../types";
import { ItineraryTextEditor } from "./ItineraryTextEditor";
import { DayActivities } from "./DayActivities";
import { DayProgress } from "./DayProgress";
import { PrintSchedule, TodayAction } from "./ScheduleActions";
import { activityMatch } from "../selectors/activitySearch";
import { dayDownload } from "../selectors/dayDownload";
import { syncDayTitle } from "../selectors/dayTitle";
import { dayRoutes } from "../selectors/mapNavigation";
import { arrivalReminders, bookingKinds } from "../selectors/reservationTiming";

const weekday = new Intl.DateTimeFormat("zh-CN", { weekday: "long", timeZone: "UTC" });

/** 优先显示确认过的主地点，无主地点时节选活动正文。追加地点只统计数量，避免误认为主地点。 */
function DayOutline({session, day, expand}: {session: AgentSession; day: DayPlan; expand: () => void}) {
  return <div>
    {(["morning","afternoon","evening"] as const).map(period => {
      const key = `${day.day}/${period}`;
      const label = {morning:"上午", afternoon:"下午", evening:"晚上"}[period];
      const place = session.slot_places?.[key]?.name.split(" · ")[0];
      const text = Array.from(day[period].trim());
      const count = session.imported_stops?.[key]?.length ?? 0;
      const departure = session.slot_departures?.[key];
      const excerpt = text.slice(0,24).join("") + (text.length > 24 ? "…" : "");
      return <div key={period}>{label} · {place || excerpt || "未安排"}
        {count > 0 && `（另有 ${count} 处）`}{departure && ` · ${departure} 离开`}</div>;
    })}
    <Button size="small" type="link" onClick={expand}>展开第 {day.day} 天</Button>
  </div>;
}

/** 日期按行程所在地的日历推进，使用 UTC 日期运算避免读者所在时区改变日号。 */
export function itineraryDate(range: DateRange | null | undefined, day: number) {
  if (!range || !Number.isInteger(day) || day < 1) return;
  const stamp = new Date(range.start + "T00:00:00Z");
  if (!Number.isFinite(stamp.valueOf())) return;
  stamp.setUTCDate(stamp.getUTCDate() + day - 1);
  const iso = stamp.toISOString().slice(0, 10);
  if (iso <= range.end) return { iso, label: iso + " " + weekday.format(stamp) };
}

/** 只过滤屏幕上的行程日；编辑仍使用原始日期和时段标识，下载仍包含全部日期。 */
export function ScheduleDays({ session, onEdit, onRename, busy }: {
  onRename: (day: number, title: string) => Promise<void>; busy: boolean;
  session: AgentSession;
  onEdit: (key: string) => void;
}) {
  const [selected, setSelected] = useState("");
  const [query, setQuery] = useState("");
  const [compact, setCompact] = useState(false);
  const snapshot = session.snapshots.at(-1);
  if (!snapshot) return null;
  const days = snapshot.itinerary.map(day => ({
    day,
    routes: dayRoutes(day.day, session.slot_places),
    date: itineraryDate(snapshot.temporal_context?.date_range, day.day),
  }));
  const active = days.some(item => String(item.day.day) === selected) ? selected : "";
  // 在筛选之前计算归属，查看单日时不重复展示已归入前一天的提醒。
  const reminders = arrivalReminders(session.reservations, days.map(item => item.day.day));
  // 先限制日期再搜索。保留原日号，不用搜索结果下标定位编辑目标。
  const results = days.filter(({day}) => !active || String(day.day) === active)
    .map(item => ({...item, match: activityMatch(item.day, session, days.length > 1 ? query : "")}));
  return <>
    {days.length > 1 && <label>查看行程日 <select value={active} onChange={event => setSelected(event.target.value)}>
      <option value="">全部日期</option>
      {days.map(({ day, date }) => <option value={day.day} key={day.day}>
        第 {day.day} 天{date && " · " + date.label}
      </option>)}
    </select></label>}
    <TodayAction days={days} show={value=>{setSelected(value);setQuery("");}}/>
    {days.length > 1 && <label> <input type="checkbox" checked={compact}
      onChange={event => setCompact(event.target.checked)}/> 行程速览</label>}
    {days.length > 1 && <div><Input allowClear style={{maxWidth: 360, marginTop: 8}}
      aria-label="查找活动或地点" placeholder="查找活动或地点"
      value={query} onChange={event => setQuery(event.target.value)}/></div>}
    <PrintSchedule session={session} days={results.filter(item=>item.match.matched)}/>
    {query.trim() && days.length > 1 && !results.some(item => item.match.matched) &&
      <p role="status">未找到匹配的行程日</p>}
    {/* 搜索时只隐藏未命中的日程，清空关键词后保留用户尚未保存的标题草稿。 */}
    {results.map(({ day, date, match, routes }) =>
      <section className="itinerary-day" hidden={!match.matched} key={day.day}>
        <h3>第 {day.day} 天 · {day.title}</h3>
        {match.names.map(name => <p className="meta-line" key={name}>匹配地点 · {name}</p>)}
        <div hidden={compact}>
          {date && syncDayTitle(day.title, date.iso) !== day.title &&
            <div className="meta-line">标题日期与行程不一致，可在修改当天标题时同步。</div>}
          <ItineraryTextEditor key={session.updated_at} summary="修改当天标题" label="当天标题" button="保存标题"
            draftAction={date ? {label:"同步标题日期", transform: title => syncDayTitle(title, date.iso)} : undefined}
            value={day.title} busy={busy} save={title=>onRename(day.day,title)}/>
        </div>
        {date && <time dateTime={date.iso}>{date.label}</time>}
        {!compact && <DayProgress key={session.id} session={session} day={day} date={date?.iso}/>}
        {!compact && match.matched && <div><a {...dayDownload(session, day, date?.iso)}>下载当天日程</a></div>}
        {!compact && routes.length > 0 && <details>
          <summary>查看时段间路线</summary>
          <div className="meta-line">按相邻时段的主地点在高德查看驾车路线，不含追加地点。</div>
          {routes.map(route => <div key={route.label}>
            <a href={route.href} target="_blank" rel="noreferrer">{route.label}</a>
          </div>)}
        </details>}
        {reminders.some(item => item.day === day.day) && <aside aria-label="预订到达提醒">
          <strong>建议最迟抵达</strong>
          {reminders.filter(item => item.day === day.day).map(({booking, time, deadline}, index) =>
            <div key={index} className="meta-line">
              {time} · {booking.name}（{deadline} {bookingKinds[booking.kind].timing}）
            </div>)}
        </aside>}
        {compact ? <DayOutline day={day} session={session} expand={() => {
          setSelected(String(day.day));
          setCompact(false);
        }}/> : <DayActivities day={day} departures={session.slot_departures} places={session.slot_places}
          stops={session.imported_stops} onEdit={onEdit}/>}
      </section>)}
    {!days.length && <p>{snapshot.summary}</p>}
  </>;
}
