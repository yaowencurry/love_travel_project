
import { mapNavigation } from "../selectors/mapNavigation";
import type { AgentSession, DayPlan } from "../types";

// 流程预览与最终页共用同一份时段和引文，刷新旧方案时兼容只有日期的笔记。
export function DayActivities({ day, places, stops, departures, onEdit }: { day: DayPlan; departures?: AgentSession["slot_departures"]; stops?: AgentSession["imported_stops"]; places?: AgentSession["slot_places"]; onEdit?: (key: string) => void }) {
  // 用已确认地点的坐标打开高德，避免同名地点定位到其他城市。
  function mapUrl(key: string) {
    const place = places?.[key];
    if (!place) return undefined;
    const params = new URLSearchParams({ position: place.lon + "," + place.lat, name: place.name,
      coordinate: place.crs === "GCJ02" ? "gaode" : "wgs84" });
    return "https://uri.amap.com/marker?" + params.toString();
  }
  function sources(period?: "morning" | "afternoon" | "evening") {
    const revised = period ? day.revised_periods?.includes(period) : day.revised_periods?.length;
    return day.citations?.filter(citation => (citation.period ?? undefined) === period).map(citation => (
      <div key={citation.note_id + citation.quote} className="meta-line">
        {revised ? "调整前的笔记依据" : "笔记原文"}「{citation.quote}」 <a href={citation.url} target="_blank" rel="noreferrer">查看原文</a>
      </div>
    ));
  }
  return <>
    {(["morning", "afternoon", "evening"] as const).map(period => (
      <section key={period} className="itinerary-period">
        {onEdit && <header className="period-tools"><strong>{{morning:"上午",afternoon:"下午",evening:"晚上"}[period]}</strong>
          <button type="button" onClick={() => onEdit(day.day + "/" + period)}>调整{{morning:"上午",afternoon:"下午",evening:"晚上"}[period]}</button>
          {places?.[day.day + "/" + period] && <><a href={mapUrl(day.day + "/" + period)} target="_blank" rel="noreferrer">查看地点</a>
            <a href={mapNavigation(places[day.day + "/" + period], "walk")} target="_blank" rel="noreferrer">步行到这里</a></>}
        </header>}
        {day[period] && <div className="meta-line">{day[period]}</div>}
        {departures?.[day.day+"/"+period] && <div className="meta-line">离开活动时间 {departures[day.day+"/"+period]}</div>}
        {stops?.[day.day + "/" + period]?.map(stop => <div key={stop.note_id + stop.poi_id}>
          <strong>{stop.name.split(" · ")[0]}</strong>{" · "}
          <a href={"https://uri.amap.com/marker?" + new URLSearchParams({position:stop.lon + "," + stop.lat,name:stop.name,coordinate:"gaode"})} target="_blank" rel="noreferrer">查看高德地点</a>
          <div className="meta-line">笔记原文「{stop.quote}」 <a href={stop.url} target="_blank" rel="noreferrer">查看笔记原文</a></div>
        </div>)}
        {sources(period)}
      </section>
    ))}
    {sources()}
  </>;
}
