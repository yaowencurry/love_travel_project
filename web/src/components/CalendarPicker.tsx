import { useState } from "react";
import { allDayRanges, calendarEvents, type CalendarEvent } from "../selectors/calendarEvents";

/** 两类入口均限制文件大小、编码。文件本身不上传。 */
async function readCalendar(file: File) {
  if (file.size > 1048576) throw new Error();
  return new TextDecoder("utf-8",{fatal:true}).decode(await file.arrayBuffer());
}

/** 标题仅用于在本机识别事件。只把起止日期交给确认卡，切题后丢弃原始选项。 */
export function CalendarDates({choose}: {choose:(start:string, end:string) => void}) {
  const [ranges, setRanges] = useState<ReturnType<typeof allDayRanges>>([]);
  const [reading, setReading] = useState(false);
  const [message, setMessage] = useState("");
  async function load(file: File) {
    setReading(true);
    setMessage("");
    setRanges([]);
    try {
      const options = allDayRanges(await readCalendar(file));
      setRanges(options);
      if (!options.length) setMessage("没有可用的单次全天事件。");
    } catch {
      setMessage("请使用不超过 1 MB 的 UTF-8 日历文件。");
    } finally {
      setReading(false);
    }
  }
  return <details>
    <summary>从全天日历选日期</summary>
    <p className="meta-line">选择本机 ICS 中的单次全天事件，只填日期，默认上午出发、下午返回。</p>
    <input type="file" aria-label="选择全天日历文件" accept=".ics" style={{maxWidth:"100%"}} disabled={reading}
      onChange={event => {
        const file = event.target.files?.[0];
        event.target.value = "";
        if (file) void load(file);
      }}/>
    {message && <div role="status">{message}</div>}
    {!!ranges.length && <select aria-label="全天事件" style={{width:"100%"}} value="" onChange={event => {
      const range = ranges[Number(event.target.value)];
      choose(range.startDate, range.endDate);
    }}>
      <option disabled value="">选择全天事件</option>
      {ranges.map((range,index) => <option key={index} value={index}>{range.startDate} 至 {range.endDate} · {range.name}</option>)}
    </select>}
  </details>;
}

/** 从本机日历中选择单个预约，进入已有核对表单。仅在用户确认后提交预订。 */
export function CalendarPicker({choose,events,setEvents}: {
  choose:(event:CalendarEvent) => void; events:CalendarEvent[]; setEvents:(events:CalendarEvent[])=>void
}) {
  const [reading, setReading] = useState(false);
  const [message, setMessage] = useState("");
  async function inspect(file: File) {
    setReading(true);
    setEvents([]);
    setMessage("");
    try {
      const options = calendarEvents(await readCalendar(file));
      setEvents(options);
      if (!options.length) setMessage("没有读到带标题且时间明确的单次预约。");
    } catch {
      setMessage("请使用不超过 1 MB 的 UTF-8 日历文件。");
    } finally {
      setReading(false);
    }
  }
  return <details>
    <summary>从日历选择预约{events.length ? ` · ${events.length} 项可选` : ""}</summary>
    <p className="meta-line">只读 UTC 或上海时区的单次事件，按北京时间显示。默认预填为入场，请核对类型和提前量。</p>
    <input aria-label="本机 ICS 文件" type="file" accept=".ics" disabled={reading}
      style={{maxWidth:"100%"}} onChange={event => {
        const file = event.target.files?.[0];
        if (file) void inspect(file);
      }}/>
    {message && <div role="status">{message}</div>}
    {!!events.length && <select style={{width:"100%"}} aria-label="选择日历事件" defaultValue=""
      onChange={event => choose(events[Number(event.target.value)])}>
      <option disabled value="">选择日历事件</option>
      {events.map((item,index) => <option key={index} value={index}>{item.date} {item.time} · {item.name}</option>)}
    </select>}
  </details>;
}
