import { WeatherDetails } from "./WeatherDetails";
import { Companion } from "../companion/Companion";
import { useEffect, useState } from "react";
import { Button, InputNumber, Popconfirm, Tabs } from "antd";
import { ChargingEstimate, ChargingTolls, detour } from "./ChargingStops";
import { ItineraryTextEditor } from "./ItineraryTextEditor";
import { ScheduleDays } from "./ScheduleDays";
import { ShareDays } from "./ShareDays";
import { GroupTools } from "./GroupTools";
import { citationUsage } from "../selectors/citationUsage";
import { PriorNoteSources } from "./PriorNoteSources";
import { mapNavigation } from "../selectors/mapNavigation";
import { appendPackingFile, tidyPackingList } from "../selectors/packingList";
import { downloadText } from "../downloadText";
import { LocalPlaceNotes } from "./LocalPlaceNotes";
import { TravelDiary } from "./TravelDiary";
import { LocationDistances } from "./LocationDistances";
import { PlaceBook } from "./PlaceBook";
import { TrailReview } from "./TrailReview";
import { ReturnPacking } from "./ReturnPacking";
import { PackingWeight } from "./PackingWeight";
import { BagDimensions } from "./BagDimensions";
import { PackingOwners } from "./PackingOwners";
import { BagOrganizer, PackingChecks, Souvenirs } from "./BagOrganizer";
import { ParkingSpot } from "./ParkingSpot";
import { ToolPanel } from "./RequestTools";
import { driveTools } from "../selectors/driveTools";
import { transport } from "../selectors/transport";
import { LocalDocuments } from "./LocalDocuments";
import { TravelLinks } from "./TravelLinks";
import { MeetingNote } from "./MeetingNote";
import { NextBooking } from "./NextBooking";
import { BookingConnection } from "./BookingConnection";
import { BookingFiles } from "./BookingFiles";
import { BoardingMemo, boardingKey } from "./BoardingMemo";
import { HotelStay } from "./HotelStay";
import { StayTools } from "./StayTools";
import { bookingKinds, bookingOverlaps, departureEstimate, shuttleChoice } from "../selectors/reservationTiming";
import { BookingTools } from "./BookingTools";
import type { AgentSession, Reservation } from "../types";

/** 每条预订单独试算。归档保存后随版本重建，路程估值不进入行程或预订。 */
/** 跨日重新挂载，防止将原日期的接驳时刻当成另一天的有效班表。 */
function ShuttleTimes({depart}: {depart:string}) {
  const [times, setTimes] = useState("");
  return <div>
    <label>{depart.slice(0,10)} 接驳发车时刻（可选）
      <input aria-label="接驳发车时刻" value={times} maxLength={500} placeholder="例如 08:00，08:30"
        onChange={event => setTimes(event.target.value)}/>
    </label>
    <div className="meta-line">仅比较手填班次，预计路程请含下车后步行时间。</div>
    <div role="status">{shuttleChoice(depart, times)}</div>
  </div>;
}

function DepartureEstimate({booking}: {booking: Reservation}) {
  const [minutes, setMinutes] = useState<number | null>(null);
  const estimate = departureEstimate(booking, minutes);
  return <details>
    <summary>倒推出发时间</summary>
    <label>预计路程 <InputNumber aria-label="预计路程分钟" min={0} max={1440}
      precision={0} value={minutes} onChange={setMinutes}/> 分钟</label>
    <div className="meta-line">按已保存的提前量 {booking.buffer_minutes} 分钟试算，不含实时路况。</div>
    <div role="status">{estimate && <>
      <strong>最迟出发 {estimate.depart}</strong><br/>建议抵达 {estimate.arrive}
    </>}</div>
    {estimate && <ShuttleTimes key={estimate.depart.slice(0,10)} depart={estimate.depart}/>}
  </details>;
}

// 金额与费用编辑器取自同一接口。版本变化（包括刚保存的编辑）后重新取数。
function BudgetLine({ session }: { session: AgentSession }) {
  const [summary, setSummary] = useState("正在读取费用…");
  useEffect(() => {
    const abort = new AbortController();
    setSummary("正在读取费用…");
    fetch(`/api/plans/${encodeURIComponent(session.id)}/costs`, { signal: abort.signal })
      .then(async response => {
        if (!response.ok) throw new Error();
        const rows: { amount: number | null }[] = await response.json();
        const known = rows.flatMap(row => row.amount === null ? [] : [row.amount]);
        const total = known.reduce((sum, amount) => sum + Math.round(amount * 100), 0) / 100;
        setSummary((known.length ? `已知费用 ${total} 元` : "预算待补") + ` · ${rows.length - known.length} 项待补价`);
      }).catch(() => { if (!abort.signal.aborted) setSummary("费用暂时无法读取"); });
    return () => abort.abort();
  }, [session.id, session.updated_at]);
  return <span role="status">{summary}</span>;
}

/** 编辑器跟随当前归档版本重建；保存失败时保留输入，错误由外层展示。 */
function BookingBuffer({minutes, busy, save}: {minutes: number; busy: boolean; save: (value: number) => Promise<void>}) {
  const [draft, setDraft] = useState<number | null>(minutes);
  return <details><summary>调整提前到达时间</summary>
    <label>预留分钟 <InputNumber value={draft} min={0} max={240} precision={0} onChange={setDraft}/></label>
    <Button disabled={draft === null || draft === minutes || draft < 0 || draft > 240} loading={busy}
      onClick={() => draft !== null && void save(draft)}>保存提前量</Button>
  </details>;
}

/** 只有存在交集才显示，避免正常行程多出一个常驻提示。 */
function BookingOverlapNotice({items}: {items: ReturnType<typeof bookingOverlaps>}) {
  if (!items.length) return null;
  return <section aria-label="预订时间核对">
    <strong>建议抵达至截止时间有重叠</strong>
    {items.map(item => <div key={item.key}>{item.names} · {item.time}</div>)}
    <div className="meta-line">请核对提前量和路程。酒店可提前到店，重叠不一定影响入住。</div>
  </section>;
}

export function TripOverview({session, onName, onRename, onPacking, onPacked, onEdit, onCosts, onCharging, onRemoveCharging, onBufferChange, onRemoveReservation, onEditReservation, busy, onReservations, onOrder, undoButton, noteImport, editTools}: {
  onPacked: (items:string[]) => Promise<void>;
  onEditReservation: (index: number) => void;
  onRemoveReservation: (index: number) => Promise<void>;
  onName: (value: string) => Promise<void>; onRename: (day: number, title: string) => Promise<void>; onPacking: (items: string[]) => Promise<void>; session: AgentSession; onEdit: (key: string) => void; onCosts: () => void; onCharging: () => void; onRemoveCharging: (index: number) => Promise<void>; busy: boolean; onBufferChange: (index: number, minutes: number) => Promise<void>; onReservations: () => void; onOrder: () => void; undoButton: React.ReactNode; noteImport: React.ReactNode; editTools: React.ReactNode;
}) {
  const snapshot = session.snapshots.at(-1);
  if (!snapshot) return null;
  const dates = snapshot.temporal_context?.date_range;
  const sources = citationUsage(snapshot.itinerary, session.imported_stops);
  // 只分享已归档且尚未勾选的物品，沿用清单顺序，不带同行人或预订信息。
  const remaining = session.packing_items?.filter(item => !session.packed_items?.includes(item)) ?? [];
  return <section className="final-output-card ready trip-overview" aria-label="最终行程">
    <header className="itinerary-title"><h2>{session.display_name || session.trip_request?.destination || "我的行程"}</h2><Button href={`/api/plans/${encodeURIComponent(session.id)}/export`} download>导出行程</Button></header>
    {/* 只有名称来源变化才重建编辑器，勾选行李或记账不会清空改名草稿。 */}
    <ItineraryTextEditor key={JSON.stringify([session.id,session.display_name,session.trip_request?.destination])} summary="修改行程名称" label="行程名称" button="保存名称"
      value={session.display_name || session.trip_request?.destination || "我的行程"} busy={busy} save={onName}/>
    {session.trip_request && <p>{session.trip_request.origin} → {session.trip_request.destination} · {session.trip_request.travelers} 人
      {" · "}<a href={"https://uri.amap.com/search?" + new URLSearchParams({keyword: session.trip_request.destination})} target="_blank" rel="noreferrer">查看目的地</a></p>}
    {dates && <p>{dates.start}{dates.start !== dates.end && " 至 " + dates.end}</p>}
    <Companion session={session}/>
    <p><BudgetLine session={session}/> <Button type="link" onClick={onCosts}>查看预算</Button></p>
    <details>
      <summary>分享给同行人</summary>
      <p className="meta-line">省略预算表和逐餐明细。预订、行李清单和正文中的价格仍会保留，转发前请核对。</p>
      <a href={`/api/plans/${encodeURIComponent(session.id)}/export?include_budget=false`} download>
        下载不含分项预算的行程单
      </a>
      <ShareDays key={session.id + session.updated_at} session={session}/>
      <GroupTools key={session.id} days={snapshot.itinerary.map(item=>item.day)}/>
    </details>
    <Tabs className="itinerary-tabs" aria-label="行程内容" items={[
{key:"days",label:"日程",children:<>
    <div className="itinerary-tools">{editTools}<Button onClick={onOrder}>调整活动顺序</Button>{undoButton}</div>
    {/* 只在清单本身发生变化时重建文本编辑器，勾选进度不冲掉正在编辑的清单。 */}
    <ItineraryTextEditor key={JSON.stringify([session.id, session.packing_items])} summary="自定义行李清单" label="行李物品，每行一件"
      button="保存清单" multiline value={(session.packing_items??[]).join("\n")} busy={busy}
      draftAction={{label:"整理清单", transform:tidyPackingList}}
      appendFile={appendPackingFile} packingPlan={session.id}
      save={value=>onPacking(value.split("\n").map(item=>item.trim()).filter(Boolean))}/>
    {!!session.packing_items?.length && <details>
      <summary>打包进度 · {session.packed_items?.length ?? 0} / {session.packing_items.length}</summary>
      <div className="meta-line">勾选后保存到本行程，导出的清单仍可独立勾选。</div>
      {remaining.length > 0 && <Button type="link" size="small" disabled={busy}
        onClick={() => downloadText("未打包清单.txt", remaining.join("\r\n"))}>下载未打包清单</Button>}
      <PackingChecks key={`checks-${session.id}`} items={session.packing_items} packed={session.packed_items ?? []} busy={busy} onPacked={onPacked}/>
      <BagOrganizer key={`organizer-${session.id}`} plan={session.id} items={session.packing_items} packed={session.packed_items ?? []}/>
      <ReturnPacking key={session.id} plan={session.id} items={session.packed_items ?? []}/>
      <PackingWeight key={`weight-${session.id}`} items={session.packing_items}/>
      <BagDimensions key={`dimensions-${session.id}`}/>
      <PackingOwners key={`owners-${session.id}`} items={session.packing_items}/>
    </details>}
    <Souvenirs key={`souvenirs-${session.id}`} plan={session.id}/>
    <PlaceBook key={`places-${session.id}`} session={session}/>
    <LocalPlaceNotes key={`notes-${session.id}`} session={session} onEdit={onEdit}/>
    <LocationDistances key={session.id + session.updated_at} session={session}/>
    <TrailReview key={session.id}/>
    {/* 与规划时的日期对应，回看归档不触发新的天气请求。 */}
    {snapshot.weather_context?.source === "open_meteo" && <WeatherDetails weather={snapshot.weather_context} />}
    <ScheduleDays onRename={onRename} busy={busy} key={session.id} session={session} onEdit={onEdit}/>

</>},
{key:"reservations",label:"预订",children:<>
    <Button onClick={onReservations}>添加已订行程</Button>
    <ToolPanel key={`transport-${session.id}`} tools={transport} title="交通与行李试算" kind="transport-tools"/>
    {!!session.reservations?.length && <NextBooking bookings={session.reservations}/>}
    <BookingOverlapNotice items={bookingOverlaps(session.reservations)}/>
    <BookingConnection key={session.id + session.updated_at} bookings={session.reservations ?? []}/>
    <BookingTools plan={session.id} key={session.id} bookings={session.reservations ?? []}>
    {({booking:r,index},hidden)=><section key={index} hidden={hidden} aria-label="已确认预订">
      <h3>已订 · {r.name}</h3><p>{r.date} {r.deadline.slice(0,5)} {bookingKinds[r.kind].timing} · {r.place.name.split(" · ")[0]}</p>
      <p>提前 {r.buffer_minutes} 分钟到达</p>
      {r.kind === "hotel" && <HotelStay key={JSON.stringify([session.id,r.name,r.date])} arrival={r.date} end={dates?.end} bookings={session.reservations}/>}
      {r.kind === "hotel" && <StayTools key={boardingKey(session.id,r)} storage={`travel:stay:${boardingKey(session.id,r)}`} travelers={session.trip_request?.travelers}/>}
      {(r.kind === "train" || r.kind === "flight") && <BoardingMemo key={boardingKey(session.id, r)}
        storage={boardingKey(session.id, r)} booking={r}/>}
      {r.cancel_by && <p>取消截止 {r.cancel_by.replace("T"," ")}（北京时间，以订单为准）</p>}
      <BookingFiles key={JSON.stringify([session.id, r.name, r.date])} plan={session.id} name={r.name}/>
      <DepartureEstimate key={`departure-${session.id}-${session.updated_at}`} booking={r}/>
      <MeetingNote key={JSON.stringify([session.id, r])} booking={r}/>
      <BookingBuffer key={session.id+session.updated_at} minutes={r.buffer_minutes} busy={busy}
        save={minutes => onBufferChange(index, minutes)}/>
      <a href={mapNavigation(r.place, "car")} target="_blank" rel="noreferrer">导航到预订地点</a>
      <Button type="link" disabled={busy} onClick={() => onEditReservation(index)}>修改预订记录</Button>
      {/* 移除只影响当前行程副本，明确区分真实退订和本地记录变更。 */}
      <Popconfirm title={`从行程移除 ${r.name}？`} description="不会取消真实订单，也不会修改预算。"
        okText="确认移除" cancelText="保留预订" onConfirm={() => onRemoveReservation(index)}>
        <Button type="link" disabled={busy}>从行程移除</Button>
      </Popconfirm>
    </section>}
    </BookingTools>

</>},
{key:"charging",label:"充电",children:<>
    <Button onClick={onCharging}>规划沿途充电</Button>
    <ParkingSpot key={session.id} plan={session.id}/>
    <ToolPanel key={`drive-${session.id}`} tools={driveTools} title="自驾试算" kind="drive-tools"/>
    {session.charging_stops?.map((s,index)=><section key={JSON.stringify([s.direct.start,s.direct.end])}>
      <h3>充电经停 · {s.arrival.end.name.split(" · ")[0]}</h3>
      <p>{s.direct.start.name.split(" · ")[0]} → {s.direct.end.name.split(" · ")[0]}，比直达{detour(s)}。</p>
      <p>到站 {s.arrival.km} 公里 / {s.arrival.minutes} 分钟，离站后 {s.onward.km} 公里 / {s.onward.minutes} 分钟。</p>
      <ChargingTolls stop={s}/>
      <ChargingEstimate key={JSON.stringify(s.arrival.end)} stop={s}/>
      <a href={"https://uri.amap.com/marker?" + new URLSearchParams({position:s.arrival.end.lon+","+s.arrival.end.lat,name:s.arrival.end.name,coordinate:"gaode"})} target="_blank" rel="noreferrer">查看充电站</a>
      {/* 仅在确认后移除归档内的这一段经停，不会向充电站发送操作。 */}
      <Popconfirm title="取消这段充电经停？" okText="确认取消" cancelText="保留经停"
        onConfirm={() => onRemoveCharging(index)}>
        <Button type="link" disabled={busy}>取消这段充电经停</Button>
      </Popconfirm>
    </section>)}

</>},
{key:"sources",label:"参考",children:<>
    <TravelDiary key={session.id} session={session}/>
    {noteImport}
    <LocalDocuments key={session.id} plan={session.id}/>
    <TravelLinks key={`links-${session.id}`} plan={session.id}/>
    {sources.size===0 && <p>当前行程还没有引用笔记。</p>}
    {Array.from(sources,([url,quotes])=><section className="source-note" key={url}>
      {Array.from(quotes,([quote,uses])=><figure key={quote}>
        <figcaption>{Array.from(uses, ([label, slot]) => slot
          ? <Button type="link" size="small" key={label} aria-label={`调整${label}`}
              disabled={busy} onClick={() => onEdit(slot)}>{label}</Button>
          : <span key={label}>{label}</span>)}</figcaption>
        <blockquote>{quote}</blockquote>
      </figure>)}<a href={url} target="_blank" rel="noreferrer">查看小红书原文</a>
    </section>)}
    <PriorNoteSources snapshots={session.snapshots} events={session.events ?? []}/>
</>}
    ]}/>
  </section>;
}
