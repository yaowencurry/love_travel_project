import { ForecastInfo } from "./ForecastInfo";
import type { WeatherContext } from "../types";
import "./weather.css";

/** 预览与正式行程复用同一份预报快照，浏览历史时不擅自用今天的天气替换原依据。 */
export function WeatherDetails({ weather }: { weather: WeatherContext }) {
  const forecast = weather.source === "open_meteo" && weather.days?.length;
  if (!forecast) {
    const legacy = weather.source === "stable_estimate";
    return (
      <section className="trip-weather" aria-label="天气参考">
        <strong>{legacy ? "历史季节估算" : "天气待核实"}</strong>
        <p>{weather.summary} {weather.family_advice}</p>
      </section>
    );
  }
  // 覆盖日与缺报日合并排序后才对应路线下标，避免某城超时导致后面日期错位。
  const calendar = [...(weather.days ?? []).map(d => d.day), ...(weather.missing_dates ?? [])].sort();
  const readAt = weather.fetched_at && new Date(weather.fetched_at);
  return (
    <section className="trip-weather" aria-label="分时天气与行程建议">
      <strong>{weather.destination} · 天气与行程建议</strong>
      <small>按当地时间整理，降水概率取时段内最高的逐小时预报值。</small>
      {weather.days?.map((day, index) => (
        <details key={day.day} open={index === 0}>
          <summary>{day.day} · {day.city || weather.destination}　{day.advice}</summary>
          {day.timezone && <small>当地时区 {day.timezone}</small>}
          {day.windows.map(slot => (
            <div className="weather-slot" key={slot.period}>
              <b>{slot.period}</b>
              <span>{slot.condition} · {slot.low}～{slot.high}℃</span>
              <span>{slot.rain_percent == null ? "降水概率待核实" : "降水 " + slot.rain_percent + "%"}</span>
              {slot.wind_kmh != null && <small>最高风速 {slot.wind_kmh} km/h</small>}
            </div>
          ))}
        </details>
      ))}
      {!!weather.missing_dates?.length && (
        <p>暂无预报，请临近出发再查。{weather.missing_dates.map(date =>
            [date,weather.route?.[calendar.indexOf(date)] || "城市待明确"].join(" ")).join("、")}</p>
      )}
      <small>
        <ForecastInfo/>
        {readAt && !Number.isNaN(readAt.getTime()) && " · 获取于 " + readAt.toLocaleString("zh-CN", {
          timeZone: "Asia/Shanghai", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
        }) + "（北京时间）"}
      </small>
    </section>
  );
}
