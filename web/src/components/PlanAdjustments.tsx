import { modelPost } from "../modelAccess";
import { ActivityOrder } from "./ActivityOrder";
import { ActivityIdeas } from "./ActivityIdeas";
import { ActivityReplace } from "./ActivityReplace";
import { PlacePicker } from "./PlacePicker";
import { ReservationEditor, ReservationCheck } from "./Reservations";
import { departureConflicts } from "../selectors/reservationTiming";
import { expenses } from "../selectors/expenseComparison";
import { useEffect, useRef, useState } from "react";
import { Alert, Button, Drawer, Input, InputNumber, Modal, Popconfirm, Select, Space, Tabs } from "antd";
import { ChargingStops } from "./ChargingStops";
import { NoteImport } from "./NoteImport";
import { TripOverview } from "./TripOverview";
import { MealBudget } from "./MealBudget";
import { ExpenseSum, RoomBudget } from "./ExpenseSum";
import { ExpenseLedger } from "./ExpenseLedger";
import { budgetSplit } from "../selectors/budgetSplit";
import { directDistance } from "../selectors/mapNavigation";
import type { AgentSession, MealBudgetLine } from "../types";

type Place = { crs?: "GCJ02" | "WGS84"; poi_id?: string; name: string; lon: number; lat: number };
type Leg = { provider?: "osrm" | "amap"; start: Place; end: Place; km: number; minutes: number; tolls_cny?: number | null };
// 两个入口复用同一条费用说明，确认路线后传给模型的金额和页面一致。
function tollText(leg: Leg): string {
  return leg.tolls_cny == null ? "" : `，单程路桥费估算 ${leg.tolls_cny} 元`;
}

type Period = "morning" | "afternoon" | "evening";
type Cost = { category: string; amount: number | null; source: string; evidence?: {text:string;url:string} | null };
const periods: Period[] = ["morning", "afternoon", "evening"];
const labels = { morning: "上午", afternoon: "下午", evening: "晚上" };

/** 仅对照紧邻的前一时段，缺少已保存时间时不越过中间活动推算。只计算当天正向间隔。 */
function VisitWindow({previous,current}:{previous?:string;current?:string}) {
  const [travel,setTravel] = useState("");
  if (!previous || !current || previous>=current) return null;
  const minutes = (clock:string)=>Number(clock.slice(0,2))*60+Number(clock.slice(3,5));
  const gap = minutes(current)-minutes(previous);
  const left = gap-Number(travel);
  return <details>
    <summary>核对活动可用时间</summary>
    <div className="meta-line">上个时段 {previous} 离开，至本次 {current} 离开共 {gap} 分钟。</div>
    <label>两地路程分钟 <input inputMode="numeric" size={6} value={travel} onChange={event=>setTravel(event.target.value)}/></label>
    <div role="status">{!/^\d{1,4}$/.test(travel) ? "请填写非负整数分钟，含换乘等候。" : left>=0 ? `可停留 ${left} 分钟` : `仅路程还差 ${-left} 分钟`}</div>
  </details>;
}

async function request<T>(url: string, method = "GET", data?: object): Promise<T> {
  // 地图、费用和保存调整不需要模型凭据。
  const response = method === "POST" && url.endsWith("/slot-suggestion")
    ? await modelPost()(url, data ?? {})
    : await fetch(url, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "请求失败，请检查输入后重试。");
  return result as T;
}

// 每段路线独立请求和重试。地点改变时 key 随之变化，卸载后忽略迟到的响应。
function RouteLeg({ pair, onUse }: { pair: { start: Place; end: Place }; onUse?: (leg: Leg) => void }) {
  const [leg, setLeg] = useState<Leg>();
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const signature = JSON.stringify(pair);
  useEffect(() => {
    let active = true;
    setError(""); setLeg(undefined);
    request<Leg>("/api/map/drive", "POST", JSON.parse(signature))
      .then(result => { if (active) setLeg(result); })
      .catch(error => {
        if (active) setError(error instanceof TypeError || error instanceof SyntaxError
          ? "驾车路线暂不可用，请检查网络。" : error.message);
      });
    return () => { active = false; };
  }, [signature, attempt]);
  if (error) {
    const km = directDistance(pair.start, pair.end);
    return <div role="status">{pair.start.name} → {pair.end.name}：{error}
      {km !== null && <p>直线距离约 {km < 1 ? `${Math.round(km * 1000)} 米` : `${km.toFixed(1)} 公里`}，不代表行车里程或用时。</p>}
      <Button onClick={() => setAttempt(value => value + 1)}>重试这段路线</Button></div>;
  }
  if (!leg) return <p role="status">正在查询驾车路线…</p>;
  return <div aria-live="polite"><p>{leg.start.name} → {leg.end.name}：{leg.km} 公里，约 {leg.minutes} 分钟{tollText(leg)}（{leg.provider === "amap" ? "高德路线估算" : "不含实时拥堵"}）</p>
    {onUse && <Button onClick={() => onUse(leg)}>加入行程要求</Button>}
    {leg.provider === "amap" ? <a href="https://www.amap.com/" target="_blank" rel="noreferrer">高德地图</a> :
      <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap contributors · OSRM</a>}</div>;
}

function MapLegs({ pairs, onUse }: { pairs: { start: Place; end: Place }[]; onUse?: (leg: Leg) => void }) {
  return <>{pairs.map((pair, index) => <RouteLeg key={index + JSON.stringify(pair)} pair={pair} onUse={onUse}/>)}</>;
}

function NearbyPlaces({ center,onSelect }: {center:Place; onSelect:(place:Place)=>void}) {
  const [hits,setHits]=useState<Place[]>([]);
  const [message,setMessage]=useState("");
  const [loading,setLoading]=useState(false);
  async function search(category:string) {
    setLoading(true);setHits([]);setMessage("");
    try {
      const places=await request<Place[]>("/api/map/nearby?category="+encodeURIComponent(category),"POST",center);
      setHits(places);setMessage(places.length ? "选中地点后将重新计算车程。费用和空闲数量请以现场为准。" : "3 公里内没有找到匹配地点。");
    } catch(e) {setMessage((e as Error).message);}
    finally {setLoading(false);}
  }
  // 查询只在点击按钮时发生，改变中心点后由调用方重新挂载，避免展示旧地点。
  return <div><Space>{["停车场","充电站"].map(category=><Button key={category} disabled={loading}
    onClick={()=>search(category)}>附近{category}</Button>)}</Space>
    <div role="status">{loading ? "正在查询高德周边地点…" : message}</div>
    {hits.map(hit=><div key={hit.poi_id}><Button type="link" onClick={()=>onSelect(hit)}>{hit.name}</Button></div>)}</div>;
}

function RouteLookup({ session, onUse, save, busy=false }: { session?: AgentSession; save?: Save; busy?: boolean; onUse?: (leg: Leg)=>void }) {
  const [destinationRevision, setDestinationRevision] = useState(0);
  const [start, setStart] = useState<Place>(); const [end, setEnd] = useState<Place>();
  const [originRevision, setOriginRevision] = useState(0);
  // 已保存的经停和相邻时段均可直接选；没有地图坐标的旧行程仍可手动搜索。
  const legs = (session?.charging_stops ?? []).map(s=>s.direct);
  const points = session?.snapshots.at(-1)?.itinerary.flatMap(d=>periods.map(period=>session.slot_places?.[d.day+"/"+period])) ?? [];
  const presets: {start:Place; end:Place}[] = [...legs];
  for (let i=1;i<points.length;i++) {
    const a=points[i-1], b=points[i];
    if (a && b && !presets.some(pair=>pair.start.lon===a.lon && pair.start.lat===a.lat && pair.end.lon===b.lon && pair.end.lat===b.lat))
      presets.push({start:a,end:b});
  }
  return <Space direction="vertical" style={{ width: "100%" }}>
    {presets.length > 0 && <Select<number> aria-label="已有自驾路段" placeholder="选择已有自驾路段" value={undefined}
      options={presets.map((pair,i)=>({value:i,label:pair.start.name.split(" · ")[0]+" → "+pair.end.name.split(" · ")[0]}))}
      onChange={i=>{setStart(presets[i].start);setEnd(presets[i].end);setOriginRevision(v=>v+1);setDestinationRevision(v=>v+1);}}/>}
    <PlacePicker key={"origin-"+originRevision} label="路线起点" initial={session?.trip_request?.origin} value={start} onChange={setStart}/>
    <PlacePicker key={"end-"+destinationRevision} label="路线终点" initial={session?.trip_request?.destination} value={end} onChange={setEnd}/>
    {end?.crs === "GCJ02" && <NearbyPlaces key={end.poi_id} center={end} onSelect={place=>{setEnd(place);setDestinationRevision(v=>v+1);}}/>}
    <MapLegs pairs={start && end ? [{ start, end }] : []} onUse={onUse}/>
    {start && end && save && <ChargingStops key={JSON.stringify([start,end])} start={start} end={end} save={save} busy={busy}/>}
  </Space>;
}

type Save = (fields: object) => Promise<void>;
function SlotEditor({ session, save, busy, initialSlot, onDirty }: {
  initialSlot: string; session: AgentSession; save: (fields:object)=>Promise<boolean>;
  busy: boolean; onDirty:(dirty:boolean)=>void;
}) {
  const days = session.snapshots.at(-1)?.itinerary ?? [];
  const slots = days.flatMap(d => periods.map(period => ({ key: d.day + "/" + period, day: d.day, period, text: d[period] })));
  // 从活动旁进入时定位原时段；旧行程或通用入口从第一段开始。
  const [index, setIndex] = useState(() => Math.max(0, slots.findIndex(item => item.key === initialSlot)));
  // 选择新时段时暂存目标。只有明确放弃本次编辑后，才清除输入并切换地图地点。
  const [pendingIndex, setPendingIndex] = useState<number | null>(null);
  const slot = slots[index];
  const [text, setText] = useState(slot?.text ?? "");
  const [place, setPlace] = useState<Place | undefined>(session.slot_places?.[slot?.key]);
  const [departure,setDeparture]=useState<string | undefined>(session.slot_departures?.[slot?.key]);
  const [instruction, setInstruction] = useState("");
  const [candidate, setCandidate] = useState("");
  const [placeRevision, setPlaceRevision] = useState(0);
  const [placePending, setPlacePending] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState("");
  // 生成只更新预览。采纳前保留手写草稿、地点和离开时间，不更改已保存的行程。
  async function suggest() {
    setGenerating(true); setError(""); setCandidate("");
    try {
      const answer = await request<{text:string}>("/api/plans/"+session.id+"/slot-suggestion","POST",
        {day:slot.day, period:slot.period, instruction});
      if (!answer.text.trim()) throw new Error("建议为空，请调整要求后再试。");
      setCandidate(answer.text);
    } catch (e) { setError((e as Error).message); }
    finally { setGenerating(false); }
  }
  function switchTo(target: number) {
    const nextSlot = slots[target];
    setPendingIndex(null);
    setPlacePending(false);
    setCandidate("");
    setIndex(target);
    setDeparture(session.slot_departures?.[nextSlot.key]);
    setError("");
    setInstruction("");
    setText(nextSlot.text);
    setPlace(session.slot_places?.[nextSlot.key]);
  }
  // 保存后归档会重新反序列化，按地点字段比较，避免同一地点因对象引用改变而误报。
  const saved = session.slot_places?.[slot?.key];
  const modified = !!slot && (placePending || text !== slot.text || instruction.trim() !== "" ||
    (departure || "") !== (session.slot_departures?.[slot.key] || "") ||
    place?.name !== saved?.name || place?.lat !== saved?.lat || place?.lon !== saved?.lon ||
    place?.crs !== saved?.crs || place?.poi_id !== saved?.poi_id);
  // 关闭抽屉和切换时段使用同一份变更判断。预览建议时也保留调整要求。
  useEffect(() => {
    onDirty(modified);
    return () => onDirty(false);
  }, [modified, onDirty]);
  if (!slot) return <p>暂无可调整的行程。</p>;
  const conflicts = departureConflicts(periods, slot.period, slot.day, departure, session.slot_departures);
  const previous = session.slot_places?.[slots[index-1]?.key];
  const next = session.slot_places?.[slots[index+1]?.key];
  return <Space direction="vertical" style={{ width: "100%" }}>
    <Select disabled={generating || busy} aria-label="选择时段" value={index} options={slots.map((s,i) => ({value:i,label:"第 " + s.day + " 天 · " + labels[s.period]}))}
      onChange={target => modified ? setPendingIndex(target) : switchTo(target)}/>
    <Modal open={pendingIndex !== null} title="放弃当前时段的修改？" okText="放弃并切换"
      cancelText="继续编辑" cancelButtonProps={{autoFocus:true}} onCancel={() => setPendingIndex(null)}
      onOk={() => pendingIndex !== null && switchTo(pendingIndex)}>
      切换后，未保存的安排、调整要求、地点和离开时间会丢失。
    </Modal>
    <Space.Compact block>
      <Input aria-label="调整要求" disabled={generating || busy} placeholder="例如：下午改成室内活动" value={instruction}
        onChange={event=>{setInstruction(event.target.value); setCandidate("");}}/>
      <Button loading={generating} disabled={!instruction.trim() || busy} onClick={suggest}>生成时段建议</Button>
    </Space.Compact>
    {error && <Alert type="error" message={error}/>}
    <ActivityIdeas key={session.id} plan={session.id} text={text} busy={generating || busy} preview={setCandidate}/>
    {candidate && <section aria-label="时段建议预览">
      <strong>时段建议</strong>
      <p style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{candidate}</p>
      <div className="meta-line">采用后替换下方草稿，并清空原地点和离开时间。保存后才生效。</div>
      <Button size="small" disabled={busy} onClick={() => {
        setText(candidate);
        setCandidate("");
        setPlacePending(false);
        setPlace(undefined);
        setDeparture(undefined);
        // 地点选择器有自己的查询框，采用新活动时也要清除旧地名及候选。
        setPlaceRevision(previous => previous + 1);
      }}>采用建议</Button>
      <Button type="link" size="small" onClick={() => setCandidate("")}>放弃建议</Button>
    </section>}
    <Input.TextArea disabled={generating || busy} aria-label="时段安排" rows={5} value={text} onChange={e => {setText(e.target.value);setDeparture(undefined);}} />
    <ActivityReplace key={slot.key} text={text} busy={generating || busy} apply={value => {
      // 与手工修改安排一致，避免沿用已经不适用的离开时间。
      setText(value);
      setDeparture(undefined);
    }}/>
    {text !== slot.text && <details><summary>对照原安排</summary><p>{slot.text}</p>
      {/* 只恢复时段文字，不改动单独选择的地点或提交修改。 */}
      <Button size="small" disabled={generating || busy} onClick={()=>{
        setText(slot.text);
        setDeparture(undefined);
      }}>恢复原安排</Button>
      <p>本次只保存这个时段。费用需在分项预算中核对。</p></details>}
    <PlacePicker key={`${slot.key}-${placeRevision}`} label="时段地点（可选）" value={place} onChange={setPlace} onPending={setPlacePending}
      savedPlaces={slots.flatMap(source => {
        // 按当前行程顺序展示，并以时段键区分同名地点，保留原始坐标系和地图标识。
        const point = session.slot_places?.[source.key];
        if (!point || source.key === slot.key) return [];
        return [{value:source.key, label:`第 ${source.day} 天 · ${labels[source.period]} · ${point.name}`, point}];
      })}/>
    {placePending && <div role="status">请选中搜索结果，或清空地点输入框再保存。</div>}
    {!place && saved && <div className="meta-line">
      {!placePending && "保存后将移除原主地点，保留追加地点。"}
      <Button type="link" size="small" disabled={busy} onClick={() => {
        setPlace(saved);
        setPlacePending(false);
        setPlaceRevision(previous => previous + 1);
      }}>恢复原地点</Button>
    </div>}
    {/* 追加地点可能与主地点同名，明确说明操作范围，独立保存并保留本地时段草稿。 */}
    {session.imported_stops?.[slot.key]?.map(stop =>
      <div key={JSON.stringify([stop.note_id, stop.poi_id])}>
        <a href={stop.url} target="_blank" rel="noreferrer">笔记追加 · {stop.name}</a>
        <Popconfirm title="立即移除这条笔记追加地点？" description="保留主地点和活动安排，不修改原笔记。"
          okText="确认移除" cancelText="保留地点"
          onConfirm={() => save({remove_imported_stop: {
            day:slot.day, period:slot.period, note_id:stop.note_id, poi_id:stop.poi_id,
          }})}>
          <Button type="link" disabled={busy || generating}>移除追加地点</Button>
        </Popconfirm>
      </div>)}
    <ReservationCheck key={slot.key} activityDay={slot.day} bookings={session.reservations??[]} place={place} text={text} manual={departure} setManual={setDeparture}/>
    {slot.period!=="morning" && <VisitWindow key={slot.key} current={departure}
      previous={session.slot_departures?.[`${slot.day}/${periods[periods.indexOf(slot.period)-1]}`]}/>}
    {!!conflicts.length && <div role="status" aria-label="离开时间顺序">
      {labels[slot.period]} {departure} 与同日{conflicts.map(item => `${labels[item.period]} ${item.time}`).join("、")}
      的离开时间倒序或相同，请核对时段。
    </div>}
    <MapLegs pairs={[...(previous && place ? [{start:previous,end:place}] : []), ...(place && next ? [{start:place,end:next}] : [])]}/>
    {place && !previous && !next && <span>给相邻时段也选择地图地点后，可查看两地车程。</span>}
    {/* 用户在地点框清空或重新生成时，显式传 null 撤销旧导航点。 */}
    <Button type="primary" loading={busy} disabled={!text.trim() || generating || placePending} onClick={async () => {
      if (await save({slot:{day:slot.day,period:slot.period,text,place:place??null,departure:departure||null}})) {
        setText(text.trim());
        setInstruction("");
        setCandidate("");
      }
    }}>保存这个时段</Button>
  </Space>;
}

function CostEditor({session, save, busy}: {session: AgentSession; save: Save; busy:boolean}) {
  const [draftMeals,setDraftMeals]=useState<MealBudgetLine[]|null>(null);
  const [rows, setRows] = useState<Cost[]>([]);
  const [error,setError]=useState("");
  const [changed,setChanged]=useState<Record<string,number|null>>({});
  // 移除本地覆盖值即可恢复最近一次读取的金额和来源。餐饮还需恢复原来的逐餐记录。
  // 不提交 null，避免将撤销误解为清空已保存的金额。
  function revertCategory(category: string) {
    if (category === "meal") setDraftMeals(null);
    setChanged(current => {
      const remaining = {...current};
      delete remaining[category];
      return remaining;
    });
  }
  useEffect(() => {
    let active=true;
    request<Cost[]>("/api/plans/"+session.id+"/costs").then(data=>{if(active){setRows(data);setChanged({});setDraftMeals(null);}})
      .catch(e=>{if(active)setError(e.message);});
    return ()=>{active=false;};
  },[session.id,session.updated_at]);
  // 空白表示待补或恢复工具默认值；填零表示确认该项不花钱。
  const values=rows.map(r=>{
    if (r.category==="meal" && draftMeals!==null) return draftMeals.length
      ? draftMeals.reduce((sum,line)=>sum+Math.round(line.per_person*line.diners*100),0)/100 : null;
    return r.category in changed ? changed[r.category] : r.amount;
  });
  const totalCents=values.reduce<number>((cents,value)=>cents+Math.round((value??0)*100),0);
  const total=totalCents/100;
  const unknown=values.filter(v=>v===null).length;
  const limit=session.trip_request?.budget_cny;
  const travelers = session.trip_request?.travelers ?? 0;
  // 只分摊已知费用。全部待补时不产生零元报价，已明确填写零元的费用可以参与计算。
  const perTraveler = values.some(value => value !== null) ? budgetSplit(totalCents, travelers) : "";
  return <Space direction="vertical" style={{width:"100%"}}>
    {error && <Alert message={error} type="error"/>}
    <MealBudget travelers={session.trip_request?.travelers ?? 1}
      lines={draftMeals ?? ("meal" in changed ? [] : session.meal_budget_lines ?? [])}
      onChange={lines=>{setDraftMeals(lines);setChanged(current=>{const next={...current};delete next.meal;return next;});}}/>
    {rows.some(row=>row.category==="hotel") && <RoomBudget busy={busy}
      apply={hotel=>setChanged(current=>({...current,hotel}))}/>}
    {rows.length > 0 && <ExpenseSum categories={expenses} busy={busy}
      onApply={(category, amount) => setChanged(current => ({...current, [category]:amount}))}/>}
    {rows.map((r,i)=><div key={r.category}><label>{expenses[r.category]}　</label>
      <InputNumber aria-label={expenses[r.category]} min={0} max={100000000} precision={2} value={values[i]} placeholder="待补充"
        onChange={v=>{if(r.category==="meal") setDraftMeals(null);setChanged({...changed,[r.category]:v});}}/> 元 · {r.category in changed || (r.category==="meal" && draftMeals!==null) ? "待保存" : r.source}
      {(r.category in changed || (r.category === "meal" && draftMeals !== null)) &&
        <Button size="small" type="link" disabled={busy} aria-label={`撤销${expenses[r.category]}修改`}
          onClick={() => revertCategory(r.category)}>撤销修改</Button>}
      {r.evidence && <div className="meta-line">笔记依据：{r.evidence.text} <a href={r.evidence.url} target="_blank" rel="noreferrer">查看出处</a></div>}</div>)}
    <strong>已知小计 {total} 元 / {limit == null ? "未设总预算" : "预算 "+limit+" 元"}</strong>
    {perTraveler && <span>已知费用按 {travelers} 人均摊：{perTraveler}</span>}
    <span>{limit == null ? "" : total>limit ? "已超预算 "+Number((total-limit).toFixed(2))+" 元。" : unknown ? "" : "预算结余 "+Number((limit-total).toFixed(2))+" 元。"}
      {unknown ? "还有 "+unknown+" 项待补。":""}</span>
    <Button type="primary" loading={busy} disabled={!Object.keys(changed).length && draftMeals===null} onClick={()=>save({costs:changed,meal_budget_lines:draftMeals})}>保存分项预算</Button>
  </Space>;
}

// 对话卡和完整行程都走 openLatest。回读完成后再挂载编辑器，避免使用 SSE 的旧版本号保存。
export function PlanAdjustments({session,onSaved,onOpenCopy,renderCard}:{
  renderCard?:(edit:(key:string)=>void,busy:boolean)=>React.ReactNode;
  onOpenCopy:(id:string)=>void;session:AgentSession;onSaved:(session:AgentSession)=>void}) {
  const [open,setOpen]=useState(false);const [busy,setBusy]=useState(false);const [feedback,setFeedback]=useState("");
  const [editorVersion,setEditorVersion]=useState(0);
  const [slotDirty, setSlotDirty] = useState(false);
  const [expenseDirty, setExpenseDirty] = useState(false);
  const [confirmClose, setConfirmClose] = useState(false);
  // 右上角、遮罩及 Esc 都经过这里，避免销毁抽屉时丢掉仍在编辑的时段。
  function requestClose() {
    if (busy) return;
    if (slotDirty || expenseDirty) setConfirmClose(true);
    else setOpen(false);
  }
  const [initialSlot,setInitialSlot]=useState("");
  const [tab,setTab]=useState("slot");
  // 预订索引只对应当前页面的归档版本。直接打开该版本，保存时由服务端拒绝过期操作。
  const [bookingIndex, setBookingIndex] = useState<number>();
  // 请求超时后保留本次标识，重试时服务端返回同一个副本。
  const copyRequest = useRef<string | null>(null);
  async function openCopy() {
    setBusy(true); setFeedback("");
    try {
      copyRequest.current ??= crypto.randomUUID();
      const result = await request<{id:string}>("/api/plans/"+session.id+"/copy", "POST",
        {version:session.updated_at, request_id:copyRequest.current});
      onOpenCopy(result.id);
    } catch (error) {
      setFeedback((error as Error).message);
    } finally {
      setBusy(false);
    }
  }
  // 内层编辑器需要在保存成功后清空录入字段，失败时保留用户输入。
  async function persist(fields:object) {
    setBusy(true);setFeedback("");
    try {
      const updated=await request<AgentSession>("/api/plans/"+session.id+"/adjustments","PATCH",{version:session.updated_at,...fields});
      onSaved(updated);setFeedback("undo_order" in fields ? "已撤销上一次调序" : "已保存");
      return true;
    } catch(e){setFeedback((e as Error).message);return false;} finally{setBusy(false);}
  }
  async function save(fields:object) {
    await persist(fields);
  }
  async function openLatest(section = "slot", slot = "") {
    // SSE 的完成事件只携带结果，重新读取归档以获取服务端保存版本。
    setEditorVersion(version=>version+1); setTab(section); setInitialSlot(slot); setBusy(true);
    try {
      const detail=await request<{session:AgentSession}>("/api/plans/"+session.id);
      onSaved(detail.session);setFeedback("");setOpen(true);
    } catch(e){setFeedback((e as Error).message);setOpen(true);}
    finally{setBusy(false);}
  }
  // 抽屉内可立即撤销；关闭抽屉或刷新后，从行程总览调用同一个版本校验接口。
  const undoButton = session.undo_move && <Button disabled={busy} onClick={()=>void save({undo_order:true})}>撤销上一次调序</Button>;
  return <>{renderCard ? renderCard(key=>void openLatest("slot",key),busy) : <TripOverview onName={value=>save({display_name:value})} onRename={(day,title)=>save({day_title:{day,title}})} onPacking={items=>save({packing_items:items})}
    onRemoveReservation={index => save({remove_reservation_index:index})}
    onPacked={items => save({packed_items:items})}
    onEditReservation={index => {setFeedback("");setBookingIndex(index);setTab("booking-edit");setOpen(true);}}
    onBufferChange={(index,minutes) => save({reservation_buffer:{index,minutes}})} busy={busy} onRemoveCharging={index => save({remove_charging_index:index})} noteImport={<NoteImport session={session} onSaved={onSaved}/>} editTools={<><Button loading={busy} onClick={()=>void openLatest()}>调整行程与预算</Button>
      <Button disabled={busy} onClick={()=>void openLatest("ledger")}>记支出</Button>
      <Button disabled={busy} onClick={()=>void openCopy()}>复制为新行程</Button></>} undoButton={!open && undoButton} session={session} onEdit={key=>void openLatest("slot",key)} onCosts={()=>void openLatest("cost")} onCharging={()=>void openLatest("map")} onReservations={()=>void openLatest("reservations")} onOrder={()=>void openLatest("order")}/> }
    {!open && feedback && <p role="status">{feedback}</p>}
    <Modal title={expenseDirty ? "放弃支出草稿？" : "放弃时段草稿？"} zIndex={1100} open={confirmClose} okText="放弃并关闭" cancelText="继续编辑"
      cancelButtonProps={{autoFocus:true}} onCancel={()=>setConfirmClose(false)}
      onOk={()=>{setConfirmClose(false);setOpen(false);}}>{expenseDirty ? "关闭后将丢失未保存的支出内容。" : "关闭后将丢失未保存的时段修改和调整要求。"}</Modal>
    <Drawer destroyOnHidden title={tab==="ledger" ? "实际支出" : tab==="booking-edit" ? "修改预订记录" : "调整行程与预算"} open={open} extra={<Button disabled={busy} onClick={requestClose}>关闭</Button>} onClose={requestClose} width="min(480px, 100vw)">
      {/* 账本独立打开，避免记账造成预算编辑器刷新并丢失未保存的分项草稿。 */}
      {tab==="booking-edit" ? <ReservationEditor key={`${session.id}-${bookingIndex}`} session={session}
        editIndex={bookingIndex} busy={busy} save={async fields => {if(await persist(fields)) setOpen(false);}}/> :
      tab==="ledger" ? <ExpenseLedger key={session.id} session={session}
        categories={expenses} busy={busy} save={persist} onDirty={setExpenseDirty}/> :
      <Tabs activeKey={tab} onChange={setTab} items={[{key:"slot",label:"局部调整",children:<SlotEditor key={editorVersion} initialSlot={initialSlot} session={session} save={persist} busy={busy} onDirty={setSlotDirty}/>},
      {key:"order",label:"活动顺序",children:<ActivityOrder key={session.updated_at} session={session} save={save} busy={busy}/>} ,
      {key:"reservations",label:"已订行程",children:<ReservationEditor key={session.id+session.updated_at} session={session} save={save} busy={busy}/>},
      {key:"map",label:"地图车程",children:<RouteLookup session={session} save={save} busy={busy}/>},
      {key:"cost",label:"分项预算",children:<CostEditor session={session} save={save} busy={busy}/>}]} />}
      {tab==="order" && undoButton}
      {feedback && <p role="status">{feedback}</p>}
    </Drawer></>;
}

// 先由用户确认地图上的两个地点，再把真实路网结果连同来源加入本次规划输入。
export function RouteBeforePlanning({onUse}:{onUse:(fact:string)=>void}) {
  const [open,setOpen]=useState(false);
  return <><Button onClick={()=>setOpen(true)}>查地图车程</Button>
    <Drawer open={open} title="规划前核对车程" onClose={()=>setOpen(false)} width="min(480px, 100vw)">
      <RouteLookup onUse={leg=>{onUse("地图路网参考（"+(leg.provider==="amap"?"高德地图":"OSRM / OpenStreetMap")+"）："+leg.start.name+" → "+leg.end.name+
        "，驾车 "+leg.km+" 公里，约 "+leg.minutes+" 分钟"+tollText(leg)+(leg.provider==="amap"?"，为高德路线估算":"，不含实时拥堵")+"。请据此安排出发和到达时间。");setOpen(false);}}/>
    </Drawer></>;
}
