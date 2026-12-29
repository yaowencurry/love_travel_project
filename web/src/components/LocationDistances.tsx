import { useState } from "react";
import type { AgentSession, MapPoint } from "../types";
import { RoutePlanner } from "./RoutePlanner";
import { stationId, type RouteLeg } from "../selectors/routeDraft";
import { tripLocations, initialBearing, mapNavigation, meetingPoint, nearbyLocations } from "../selectors/mapNavigation";

/** 按给定步速估计理论下限。筛选仅排除直线距离就不可能到达的地点，不推断道路可达性。 */
function WalkingRange({origin, nearby}:{origin:Parameters<typeof nearbyLocations>[1]; nearby:ReturnType<typeof nearbyLocations>}) {
  const [speed,setSpeed] = useState("");
  const [minutes,setMinutes] = useState("");
  const valid = /^\d{1,2}(\.\d{1,2})?$/.test(speed) && Number(speed)>0 &&
    /^\d{1,4}$/.test(minutes) && Number(minutes)>0;
  const matches = valid ? nearby.flatMap(({point,km})=>{
    const lower = Math.ceil(km * 60 / Number(speed));
    return lower <= Number(minutes) ? [{point,lower}] : [];
  }) : [];
  return <details>
    <summary>按步行时间筛选</summary>
    <div className="meta-line">直线用时是理论下限，实际步行路线需另查。</div>
    <label>步行时速 <input size={5} inputMode="decimal" value={speed} onChange={event=>setSpeed(event.target.value)}/> 公里</label>
    <div><label>可用分钟 <input size={5} inputMode="numeric" value={minutes} onChange={event=>setMinutes(event.target.value)}/></label></div>
    {valid && !matches.length && <div role="status">没有候选，请增加可用时间。</div>}
    {/* 只填一项时明确还缺什么，避免空白区被理解为没有候选。 */}
    {Boolean(speed) !== Boolean(minutes) && <div role="status">{minutes ? "请填写步行时速" : "请填写可用分钟"}</div>}
    {speed && minutes && !valid && <div role="alert">请输入正数时速和整数分钟。</div>}
    {matches.map(({point,lower})=><p key={`${point.lon}/${point.lat}`}>
      {point.name} · 至少 {lower} 分钟 <a href={mapNavigation(point,"walk",origin)} target="_blank" rel="noreferrer">核对步行路线</a>
    </p>)}
  </details>;
}

/** 仅使用同坐标系的已知地点。每次从末站重新排序，累计未取整距离，最后一次性显示到百米。 */
function MeasureRoute({origin,points,legs,setLegs,plan}:{
  origin:MapPoint;points:MapPoint[];legs:RouteLeg[];setLegs:(next:RouteLeg[])=>void;plan:string;
}) {
  const [choice,setChoice] = useState("");
  const last = legs.at(-1)?.point ?? origin;
  const options = nearbyLocations(points,last).filter(item=>item.km>0);
  const back = options.find(item=>stationId(item.point)===stationId(origin));
  const selected = choice && options[Number(choice)];
  function append(leg:{point:MapPoint;km:number}) {
    setLegs([...legs,leg]);
    setChoice("");
  }
  return <details>
    <summary>测量多段距离</summary>
    <div className="meta-line">按直线相加，切换起点会清空路线。</div>
    <label>下一站<select style={{width:"100%"}} value={choice} onChange={event=>setChoice(event.target.value)}>
      <option value="">请选择地点</option>
      {options.map(({point},index)=><option key={index} value={index}>{point.name}</option>)}
    </select></label>
    <button type="button" disabled={!selected} onClick={()=>selected && append(selected)}>加入路线</button>
    <button type="button" disabled={!back} onClick={()=>back && append(back)}>返回起点</button>
    <button type="button" disabled={!legs.length} onClick={()=>{setLegs(legs.slice(0,-1));setChoice("");}}>撤回末站</button>
    <div style={{overflowWrap:"anywhere"}}>{[origin,...legs.map(leg=>leg.point)].map(point=>point.name).join(" → ")}</div>
    {/* 各段分别显示米数，合计仍使用未取整公里数。 */}
    {legs.map((leg,index) => <div key={index}>第 {index+1} 段 · 本段直线 {Math.round(leg.km*1000)} 米</div>)}
    <div role="status">合计 {legs.reduce((sum,leg)=>sum+leg.km,0).toFixed(1)} 公里</div>
    <RoutePlanner plan={plan} origin={origin} points={points} legs={legs} replace={next=>{setLegs(next);setChoice("");}}/>
  </details>;
}

/** 外部坐标只用于本轮比较，必须指定坐标系，不获取设备位置或将坐标带入导航链接。 */
function ExternalOrigin({points}:{points:MapPoint[]}) {
  const [crs,setCrs] = useState("");
  const [value,setValue] = useState("");
  const match = /^([+-]?\d+(?:\.\d+)?)\s*[,，]\s*([+-]?\d+(?:\.\d+)?)$/.exec(value.trim());
  const valid = match && Math.abs(Number(match[1]))<=180 && Math.abs(Number(match[2]))<=90;
  const nearest = valid && (crs==="GCJ02" || crs==="WGS84") ? nearbyLocations(points,{
    name:"外部起点",crs,lon:Number(match[1]),lat:Number(match[2]),
  })[0] : undefined;
  return <details>
    <summary>从外部坐标找最近地点</summary>
    <div><label>输入坐标系 <select value={crs} onChange={event=>setCrs(event.target.value)}>
      <option value="">请选择</option><option value="GCJ02">高德 GCJ02</option><option value="WGS84">GPS WGS84</option>
    </select></label></div>
    <label>外部经纬度 <input size={20} placeholder="经度,纬度" value={value} onChange={event=>setValue(event.target.value)}/></label>
    {/* 只按明确操作换序，不能根据数值自动推断坐标系或方向。 */}
    {match && <button type="button" onClick={() => setValue(`${match[2]},${match[1]}`)}>交换经纬度</button>}
    <div role="status" style={{overflowWrap:"anywhere"}}>{!value ? "仅在本机比较相同坐标系。" : !crs ? "请先选择输入坐标系" : !valid ? "请核对经纬度，先经度后纬度。" : nearest
      ? `${nearest.point.name} · 直线约 ${Math.round(nearest.km*1000)} 米` : "没有同坐标系的有效地点。"}</div>
  </details>;
}

/** 只使用当前行程已有的位置，不获取设备定位。地图链接由用户主动打开。 */
export function LocationDistances({ session }: { session: AgentSession }) {
  const [selected, setSelected] = useState(0);
  // 起点和路线一起管理，取消切换时保持原有分段以及同行者选择。
  const [legs,setLegs] = useState<RouteLeg[]>([]);
  const [second, setSecond] = useState("");
  const [bearings,setBearings] = useState(false);
  const points = tripLocations(session);
  if (points.length < 2) return points.length ? <ExternalOrigin points={points}/> : null;
  const origin = points[selected] ?? points[0];
  const indices = new Map(points.map((point, index) => [point, index]));
  const nearby = nearbyLocations(points, origin);
  const companion = second ? points[Number(second)] : undefined;
  const meeting = companion && meetingPoint(nearby, companion);
  const skipped = points.length - nearby.length - 1;
  return <details>
    <summary>比较地点远近</summary>
    <ExternalOrigin points={points}/>
    <label>测距起点 <select style={{width:"100%"}} value={selected}
      onChange={event => {
        if (legs.length && !window.confirm(`切换起点将清空 ${legs.length} 段路线，继续吗？`)) return;
        setLegs([]);
        setSelected(Number(event.target.value));
        setSecond("");
      }}>
      {points.map((point, index) => <option key={index} value={index}>{point.name}</option>)}
    </select></label>
    {nearby.length >= 2 && <label>同行者起点
      <select style={{width:"100%"}} value={second} onChange={event => setSecond(event.target.value)}>
        <option value="">选另一处起点，试算会合地点</option>
        {nearby.map(({point}) => <option key={indices.get(point)} value={indices.get(point)}>{point.name}</option>)}
      </select>
    </label>}
    {meeting && companion && <section aria-label="会合地点建议">
      <strong>建议会合 · {meeting.point.name}</strong>
      <div className="meta-line">比较两处起点以外的行程地点，优先缩短较远一方的直线距离。</div>
      <div>你约 {meeting.km.toFixed(1)} 公里 · <a href={mapNavigation(meeting.point,"car",origin)}
        target="_blank" rel="noreferrer">你的路线</a></div>
      <div>同行者约 {meeting.other.toFixed(1)} 公里 · <a href={mapNavigation(meeting.point,"car",companion)}
        target="_blank" rel="noreferrer">同行者路线</a></div>
    </section>}
    {!!nearby.length && <WalkingRange origin={origin} nearby={nearby}/>}
    {!!nearby.length && <MeasureRoute plan={session.id} key={JSON.stringify([selected,points])} origin={origin} points={points} legs={legs} setLegs={setLegs}/>}
    {!!nearby.length && <label><input type="checkbox" checked={bearings} onChange={event=>setBearings(event.target.checked)}/>显示直线方位（正北为 0°）</label>}
    <p className="meta-line">按直线距离排序，实际路程请联网查看地图。
      {skipped > 0 && `另有 ${skipped} 处坐标系不同或坐标无效。`}</p>
    {nearby.map(({point, km}) => <p key={`${point.lon}/${point.lat}`} data-distance-km={km}>
      {bearings && <span>{initialBearing(origin,point)} · </span>}
      {km < 1 ? `${Math.round(km * 1000)} 米` : `${km.toFixed(1)} 公里`} · {point.name}{" "}
      <a href={mapNavigation(point, "car", origin)} target="_blank" rel="noreferrer">驾车路线</a>
    </p>)}
  </details>;
}
