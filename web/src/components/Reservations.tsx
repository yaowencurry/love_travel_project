import { useEffect, useState } from "react";

/** 只调整当前时段的草稿。跨日需用户先改活动日期，不能对 24 小时取余后悄悄写到原日。 */
function ShiftClock({clock,apply}:{clock:string;apply:(time:string)=>void}) {
  const [delta,setDelta] = useState("");
  const [hour,minute] = clock.split(":").map(Number);
  const valid = /^[+-]?\d{1,4}$/.test(delta.trim()) && Number(delta)!==0;
  const next = hour*60+minute+Number(delta);
  const result = valid && next>=0 && next<1440 ? [Math.floor(next/60),next%60].map(value=>String(value).padStart(2,"0")).join(":") : "";
  return <details>
    <summary>按分钟调整离开时间</summary>
    <label>调整分钟 <input size={6} placeholder="如 -15" value={delta} onChange={event=>setDelta(event.target.value)}/></label>
    <div role="status">{result || (valid ? "调整后跨日，请先核对日期。" : "提前填负数，推迟填正数。")}</div>
    <button type="button" disabled={!result} onClick={()=>apply(result)}>采用新时刻</button>
  </details>;
}
import { Alert, Button, Input, InputNumber, Select, Space } from "antd";
import type { AgentSession, MapPoint, Reservation } from "../types";
import { bookingKinds, reachableBookings, arrivalMargin } from "../selectors/reservationTiming";
import { PlacePicker } from "./PlacePicker";
import { CalendarPicker } from "./CalendarPicker";
import type { CalendarEvent } from "../selectors/calendarEvents";
import { ConfirmationText } from "./ConfirmationText";
import { bookingDay } from "../selectors/bookingDay";
import { flightConfirmation } from "../selectors/flightConfirmation";

const clock = "(?:[01]?\\d|2[0-3])[:：][0-5]\\d";
const timestamp = new RegExp(clock);
// 本地解析确认文字；只预填能识别的字段，酒店必须明确“最晚到店”才预填时间。
function parse(text: string) {
  const kind = /酒店|宾馆|民宿|入住/.test(text) ? "hotel" : "train";
  const date = text.match(/(\d{4})[-年/.](\d{1,2})[-月/.](\d{1,2})/);
  const train = text.match(/\b([GDCKTZ]\d{1,5})\b/i) ?? text.match(/([GDCKTZ]\d{1,5})/i);
  const hotel = text.match(/(?:酒店名称[：:]\s*)?([\u4e00-\u9fffA-Za-z0-9·]{2,28}(?:酒店|宾馆|民宿))/);
  const station = text.match(/(?:出发站|发车站|乘车站)[：:]\s*([^，,。；;\s]+)/) ?? text.match(/([\u4e00-\u9fff]{2,10}站)(?=\s*(?:开|发车|→|至|\d))/);
  const time = kind === "hotel" ? text.match(new RegExp("(?:最晚(?:到店|入住)|保留至)[：:]?\\s*("+clock+")"))?.[1] :
    text.match(new RegExp("("+clock+")\\s*(?:开|发车|出发)"))?.[1] ?? text.match(new RegExp("(?:发车|开车)[时间：:\\s]*("+clock+")"))?.[1] ?? (text.match(new RegExp(clock,"g"))?.length===1 ? text.match(timestamp)?.[0] : "");
  return {kind, name:(kind==="hotel" ? hotel?.[1] : train?.[1]) ?? "", query:(kind==="hotel" ? hotel?.[1] : station?.[1]) ?? "",
    date:date ? [date[1],date[2].padStart(2,"0"),date[3].padStart(2,"0")].join("-") : "", time:time?.replace("：",":").padStart(5,"0") ?? ""} as const;
}

export function ReservationEditor({session,save,busy,editIndex}:{
  session:AgentSession;save:(fields:object)=>Promise<void>;busy:boolean;editIndex?:number
}) {
  // 编辑沿用已核对的地点和提前量，不要求用户重新粘贴可能含隐私的订单原文。
  const original = editIndex === undefined ? undefined : session.reservations?.[editIndex];
  const [raw,setRaw]=useState(""); const [review,setReview]=useState(!!original);
  const [kind,setKind]=useState<Reservation["kind"]>(original?.kind ?? "train");const [name,setName]=useState(original?.name ?? "");
  const [date,setDate]=useState(original?.date ?? ""); const [time,setTime]=useState(original?.deadline.slice(0,5) ?? "");
  const [buffer,setBuffer]=useState(original?.buffer_minutes ?? 0);
  // 仅使用手工核对的期限，不从酒店政策正文推断可否免费退订。
  const [cancelBy, setCancelBy] = useState(original?.cancel_by ?? "");
  const invalidCutoff = kind === "hotel" && !!cancelBy && !!date && !!time && cancelBy > `${date}T${time}`;
  const [query,setQuery]=useState("");const [place,setPlace]=useState<MapPoint | undefined>(original?.place);
  const [day,setDay]=useState(original?.day ?? 1);
  const [fromCalendar, setFromCalendar] = useState(false);
  // 返回核对前的选择页时复用已解析的事件，不保留文件原文，也不写入行程。
  const [calendarOptions,setCalendarOptions] = useState<CalendarEvent[]>([]);
  const snap=session.snapshots.at(-1);
  // 确认单和手工改期使用同一日期来源。未注明旅行日期的旧归档仍由用户选天。
  const range = snap?.temporal_context?.date_range;
  const matchedDay = range ? bookingDay(date, range, snap?.itinerary ?? []) : day;
  function inspect() {
    setCancelBy("");
    setFromCalendar(false);
    const parsed=flightConfirmation(raw) ?? parse(raw);
    setKind(parsed.kind);setName(parsed.name);setQuery(parsed.query);setPlace(undefined);
    setDate(parsed.date);setTime(parsed.time);setBuffer(bookingKinds[parsed.kind].buffer);setDay(1);
    setReview(true);
  }
  if(editIndex !== undefined && !original) return <p>找不到这条预订，请刷新行程。</p>;
  if(!review)return <Space direction="vertical" style={{width:"100%"}}>
    <ConfirmationText value={raw} change={setRaw}/>
    <Button type="primary" disabled={!raw.trim()} onClick={inspect}>核对预订</Button>
    <Button type="link" onClick={() => {
      // 手填场馆预约，不从粘贴的车票或酒店文字猜入场时间。
      setFromCalendar(false);
      setKind("admission");setName("");setPlace(undefined);setQuery("");setDate("");setTime("");
      setBuffer(bookingKinds.admission.buffer);setDay(1);setReview(true);
    }}>手动录入预约入场</Button>
    <CalendarPicker events={calendarOptions} setEvents={setCalendarOptions} choose={event => {
      // 地点只作为查询词，必须重新核对地图坐标。日历内的提醒设置不代替提前量。
      setFromCalendar(true);
      setKind("admission");setName(event.name);setDate(event.date);setTime(event.time);
      setPlace(undefined);setQuery(event.location);setBuffer(0);setDay(1);setReview(true);
    }}/></Space>;
  return <Space direction="vertical" style={{width:"100%"}}>
    {original && <div className="meta-line">只更新行程中的记录，不会改签或修改真实订单。</div>}
    <Select<Reservation["kind"]> aria-label="预订类型" value={kind}
      options={Object.entries(bookingKinds).map(([value,item]) => ({value,label:"已订"+item.name}))}
      onChange={next=>{
        setKind(next);setBuffer(bookingKinds[next].buffer);setCancelBy("");
        // 日历事件的开始时间和地点独立于分类，改为车票时仍应保留供用户核对。
        if (!fromCalendar) {setTime("");setPlace(undefined);setQuery("");}
      }}/>
    {kind === "flight" && <div className="meta-line">仅按北京时间记录单段航班。请核对起飞时间和出发航站楼，按航司要求调整提前量。不会同步航班动态。</div>}
    <Input aria-label="预订名称" placeholder={bookingKinds[kind].placeholder} value={name} onChange={e=>setName(e.target.value)}/>
    {Array.from(name.trim()).length > 80 && <div role="alert">请将预订名称缩短到 80 个字符以内。</div>}
    <label>预订日期 <input aria-label="预订日期" type="date" value={date} onChange={e=>setDate(e.target.value)}/></label>
    {range ? <div role="status">{matchedDay ? `对应行程第 ${matchedDay} 天` :
      date ? `没有对应的行程日，请核对预订日期（${range.start} 至 ${range.end}）。` : "填写日期后自动匹配行程日"}</div> :
      <Select aria-label="对应行程日" value={day} options={snap?.itinerary.map(d=>({value:d.day,label:"第 "+d.day+" 天"}))} onChange={setDay}/>}
    <label>{bookingKinds[kind].timing}时间 <input aria-label="预订截止时间" type="time" value={time} onChange={e=>setTime(e.target.value)}/></label>
    {kind === "hotel" && <div>
      <label>取消截止时间（可选，北京时间） <input aria-label="取消截止时间" type="datetime-local"
        value={cancelBy} onChange={event => setCancelBy(event.target.value)}/></label>
      {invalidCutoff && <div role="alert">取消期限不能晚于最晚到店时间。</div>}
      <div className="meta-line">按订单填写。导出后可下载取消期限日历，不会自动退订。</div>
    </div>}
    <PlacePicker key={kind} label="确认预订地点" initial={query} value={place} onChange={setPlace}/>
    <label>提前到达（分钟） <InputNumber aria-label="提前到达分钟" value={buffer} min={0} max={240} precision={0} onChange={v=>setBuffer(v??0)}/></label>
    <Space>{!original && <Button onClick={()=>setReview(false)}>返回原文</Button>}
      <Button type="primary" loading={busy} disabled={invalidCutoff||!matchedDay||!name.trim()||Array.from(name.trim()).length>80||!date||!time||!place}
        onClick={() => {
          // 仅改车次或地点时，保持原始票面时间的秒级精度。
          const deadline = original && original.deadline.slice(0,5) === time ? original.deadline : time;
          const booking = {kind,name:name.trim(),day:matchedDay,date,deadline,buffer_minutes:buffer,place,
            cancel_by:kind === "hotel" && cancelBy ? cancelBy : undefined};
          return save(original ? {reservation_edit:{index:editIndex,booking}} : {reservation:booking});
        }}>{original ? "保存预订修改" : "确认加入行程"}</Button></Space>
  </Space>;
}

export function ReservationCheck({bookings,activityDay,place,text,manual,setManual}:{bookings:Reservation[];activityDay:number;place?:MapPoint;text:string;manual?:string;setManual:(s:string)=>void}) {
  const [index,setIndex]=useState(0);
  const [minutes,setMinutes]=useState<number>();const [error,setError]=useState("");const [retry,setRetry]=useState(0);
  const options = reachableBookings(bookings, activityDay);
  const booking = options[index] ?? options[0];
  // 手动试算包含步行、等车和换乘。只作用于当前起终点，不写入地图缓存或归档。
  const [estimate, setEstimate] = useState<string>();
  const estimating = estimate !== undefined;
  // 逐个检查时刻两侧的交通动词，去除重复值。禁止从 28:00 一类无效输入截取 8:00。
  const times = [...new Set([...text.matchAll(new RegExp(`(?<!\\d)${clock}(?!\\d)`,"g"))].flatMap(match=>{
    const before = text.slice(0,match.index);
    const after = text.slice((match.index ?? 0)+match[0].length);
    return /(?:结束|离开|出发)[于：:\s]*$/.test(before) || /^\s*(?:结束|离开|出发)/.test(after)
      ? [match[0].replace("：",":").padStart(5,"0")] : [];
  }))];
  const depart=manual??(times.length===1 ? times[0] : "");
  const endpoints=place && booking && !estimating ? JSON.stringify({start:place,end:booking.place}) : "";
  useEffect(() => setEstimate(undefined), [place?.lon, place?.lat, place?.crs, index]);
  useEffect(()=>{
    const abort=new AbortController();setMinutes(undefined);setError("");
    if(endpoints)fetch("/api/map/drive",{method:"POST",headers:{"Content-Type":"application/json"},body:endpoints,signal:abort.signal})
      .then(async r=>{if(!r.ok)throw Error();return r.json();}).then(r=>{if(!abort.signal.aborted)setMinutes(r.minutes);})
      .catch(()=>{if(!abort.signal.aborted)setError("车程暂不可用");});
    return ()=>abort.abort();
  },[endpoints,retry]);
  // 没有当天或次日预订也允许单独记录离开时间。此时只显示用户填写的值，
  // 防止从活动描述猜出的时间在清空、刷新后又出现。
  const departureField = <>
    {times.length>1 && <label>安排中有多个时刻
      <select aria-label="选择离开时刻" value={manual && times.includes(manual) ? manual : ""}
        onChange={event=>setManual(event.target.value)}>
        <option value="">请选择或手填</option>
        {times.map(time=><option key={time}>{time}</option>)}
      </select>
    </label>}
    <label>离开活动时间 <input type="time" aria-label="离开活动时间"
      value={booking ? depart : manual ?? ""} onChange={event => setManual(event.target.value)}/></label>
    {depart && (booking || manual) && <ShiftClock key={depart} clock={depart} apply={setManual}/>}
  </>;
  if(!booking)return departureField;
  const duration = estimate === undefined ? minutes :
    /^\d{1,4}$/.test(estimate) && Number(estimate) <= 1440 ? Number(estimate) : undefined;
  const gap=duration!==undefined && depart ? arrivalMargin(booking, activityDay, depart, duration) : undefined;
  const source = estimating ? "手动估计全程 " : "驾车约 ";
  return <section aria-label="核对已订行程"><strong>离开活动后能否赶上预订？</strong>
    <Select style={{width:"100%"}} aria-label="要赶的预订" value={index} onChange={setIndex}
      options={options.map((r,i)=>({value:i,label:r.name+" · "+(r.day===activityDay?"当天 ":"次日 ")+r.deadline.slice(0,5)}))}/>
    {departureField}
    <div><label><input type="checkbox" checked={estimating}
      onChange={event=>setEstimate(event.target.checked ? "" : undefined)}/> 手动估计路程</label></div>
    {estimating && <Input aria-label="全程分钟" inputMode="numeric" placeholder="全程分钟，含步行和换乘"
      value={estimate} onChange={event=>setEstimate(event.target.value)}/>}
    {gap!==undefined ? <Alert type={gap<0?"warning":"success"} message={(gap<0?"预计晚到 "+(-gap):"预计余量 "+gap)+" 分钟"} description={source+duration+" 分钟，已预留 "+booking.buffer_minutes+" 分钟提前到达。"}/> :
      estimating ? <div role="status">{duration === undefined ? "请填 0 至 1440 的整数分钟，仅用于试算。" : "请核对离开时间。"}</div> :
      <div role="status">{!place?"请选择时段地点以核算车程。":error?<>{error} <Button onClick={()=>setRetry(x=>x+1)}>重查车程</Button></>:!depart?"请核对离开时间。":"正在核算车程…"}</div>}
  </section>;
}
