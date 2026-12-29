import { modelPost } from "../modelAccess";
import { useState } from "react";
import { Alert, Button, Drawer, Input, Select, Space } from "antd";
import type { AgentSession, MapPoint, PlanDetail } from "../types";
import { directDistance } from "../selectors/mapNavigation";
import { placeUsage } from "../selectors/placeUsage";

type Candidate = { search_query: string; place: string; quote: string; places: MapPoint[] };
type Preview = { ticket: string; title: string; url: string; items: Candidate[] };
const periods = [["morning","上午"], ["afternoon","下午"], ["evening","晚上"]] as const;

/** 同一地点可能来自不同笔记。用地图标识提醒用户，是否允许加入由服务端按笔记和地点共同校验。 */
function SlotPreview({session, slot, text, poi}: {
  session: AgentSession; slot: string; text: string; poi?: string;
}) {
  const place = session.slot_places?.[slot];
  const stops = session.imported_stops?.[slot] ?? [];
  const duplicate = placeUsage(session, slot, poi);
  return <section aria-label="加入前核对">
    <div>现有安排 · {text || "暂无活动"}</div>
    <div className="meta-line">主地点 · {place?.name ?? "未选择"}，已追加 {stops.length} 处</div>
    {duplicate && <div role="status">这个地点已在这个时段，请核对是否需要再次加入。</div>}
  </section>;
}

export function NoteImport({session, onSaved}: {session: AgentSession; onSaved: (s: AgentSession) => void}) {
  const [open, setOpen] = useState(false);
  const [share, setShare] = useState("");
  const [preview, setPreview] = useState<Preview>();
  const [index, setIndex] = useState(0);
  const [poi, setPoi] = useState<string>();
  const [slot, setSlot] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");
  // 预览内容和保存时的版本必须来自同一次读取，避免用旧页面展示新版本的空闲时段。
  const [baseline, setBaseline] = useState(session);
  const item = preview?.items[index];
  const slots = baseline.snapshots.at(-1)?.itinerary.flatMap(day => periods.map(([key,label]) =>
    ({value:day.day + "/" + key, label:"第 " + day.day + " 天 · " + label, text:day[key]}))) ?? [];
  const selectedSlot = slots.find(option => option.value === slot);
  // 只比较同一坐标系的主地点。已在该时段的候选不重复推荐，相同距离沿用日程顺序。
  const point = poi ? item?.places.find(place => place.poi_id === poi) : undefined;
  const existing = slots.flatMap(option => {
    const usage = placeUsage(baseline, option.value, poi);
    return usage ? [{option, usage}] : [];
  });
  const nearest = point && slots.flatMap(option => {
    const main = baseline.slot_places?.[option.value];
    if (!main || placeUsage(baseline, option.value, poi)) return [];
    const distance = directDistance(main, point);
    return distance === null ? [] : [{option, distance, name:main.name.split(" · ")[0]}];
  }).sort((first,second) => first.distance - second.distance)[0];

  // 完成事件可能早于归档落盘。读取笔记时记录服务端版本，确认时防止覆盖并发编辑。
  async function submit() {
    setBusy(true); setError("");
    try {
      const [day, period] = (slot ?? "").split("/");
      if (!preview) {
        const detail = await fetch("/api/plans/" + session.id);
        if (!detail.ok) throw new Error("读取行程失败，请重试。");
        const plan: PlanDetail = await detail.json();
        setBaseline(plan.session);
      }
      // 只有预览时可能调用模型提取地点，确认添加只写入用户选中的地点。
      const base = "/api/plans/" + session.id + "/note-import/";
      const res = preview
        ? await fetch(base + "apply", {method:"POST", headers:{"Content-Type":"application/json"},
            body:JSON.stringify({version:baseline.updated_at, day:Number(day), period, ticket:preview.ticket, candidate:index, poi_id:poi})})
        : await modelPost()(base + "preview", {text: share});
      const data = await res.json();
      if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "处理失败，请重新核对输入。");
      if (preview) {
        onSaved(data); setOpen(false); setFeedback("已加入" + slots.find(s=>s.value===slot)?.label);
      } else {
        setPreview(data); setIndex(0); setPoi(undefined); setSlot(undefined);
      }
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  return <><Button onClick={()=>{setOpen(true);setPreview(undefined);setShare("");setError("");setFeedback("");}}>从小红书加入地点</Button>
    {feedback && <span role="status">{feedback}</span>}
    <Drawer open={open} title="从小红书加入地点" width="min(460px, 100vw)" onClose={()=>{if(!busy)setOpen(false);}} closable={!busy}>
      <Space direction="vertical" style={{width:"100%"}}>
        {!preview ? <Input.TextArea aria-label="小红书分享链接" placeholder="粘贴小红书笔记链接或分享文字" rows={3} value={share} disabled={busy} onChange={e=>setShare(e.target.value)}/> : <>
          <a href={preview.url} target="_blank" rel="noreferrer">{preview.title || "查看笔记"}</a>
          {item ? <>
            <Select aria-label="笔记中的地点" style={{width:"100%"}} value={index} disabled={busy}
              options={preview.items.map((v,i)=>({value:i,label:v.place}))} onChange={i=>{setIndex(i);setPoi(undefined);}}/>
            <blockquote>笔记原文「{item.quote}」</blockquote>
            <label>核对高德地点</label>
            {item.search_query !== item.place && <p>高德未找到笔记中的全称，以下为“{item.search_query}”的候选，请核对名称和地址。</p>}
            <Select aria-label="高德地点" style={{width:"100%"}} value={poi} disabled={busy} placeholder="按城市和地址选择" options={item.places.map(p=>({value:p.poi_id,label:p.name}))} onChange={setPoi}/>
            {!item.places.length && <p>高德没有找到这个地点，可选择笔记中的其他地点。</p>}
            <label>加入哪个时段</label>
            {existing.length > 0 && <section aria-label="已安排时段" style={{maxHeight:150, overflowY:"auto"}}>
              <div className="meta-line">行程中已有该地点，点击核对原安排。</div>
              {existing.map(({option, usage}) => <div key={option.value}>
                <Button size="small" type="link" disabled={busy}
                  onClick={() => setSlot(option.value)}>{option.label} · {usage}</Button>
              </div>)}
            </section>}
            {nearest && <section aria-label="附近时段推荐">
              <div className="meta-line">最近主地点 · {nearest.option.label} · {nearest.name}，
                直线约 {nearest.distance < 1 ? `${Math.round(nearest.distance * 1000)} 米` : `${nearest.distance.toFixed(1)} 公里`}</div>
              <Button size="small" type="link" disabled={busy || slot === nearest.option.value}
                onClick={() => setSlot(nearest.option.value)}>选用最近时段</Button>
            </section>}
            <Select aria-label="加入时段" style={{width:"100%"}} value={slot} disabled={busy} placeholder="选择日期和时段" options={slots} onChange={setSlot}/>
            {selectedSlot && <SlotPreview session={baseline} slot={selectedSlot.value} text={selectedSlot.text} poi={poi}/>}
          </> : <p>正文里没有可核对的地点，请换一篇笔记。</p>}
          <Button type="link" disabled={busy} onClick={()=>{setPreview(undefined);setError("");}}>重新读取笔记</Button>
        </>}
        {error && <Alert type="error" message={error}/>}
        {(!preview || item) && <Button type="primary" loading={busy} disabled={preview ? !poi || !slot : !share.trim()} onClick={submit}>{preview ? "加入这个时段" : "读取笔记"}</Button>}
      </Space>
    </Drawer></>;
}
