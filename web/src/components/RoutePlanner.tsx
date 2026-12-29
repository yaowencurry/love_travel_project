import { useState } from "react";
import { Button } from "antd";
import type { MapPoint } from "../types";
import { insertStop, navigationText, rebuildLegs, restoreLegs, routeTimes, stationId, type RouteLeg } from "../selectors/routeDraft";
import { useLocalPairs } from "../hooks/useLocalPairs";
import { downloadText } from "../downloadText";

/** 时长属于具体路段，改站后重建输入，避免套用上一条路的车程。 */
function ArrivalTable({legs}:{legs:RouteLeg[]}) {
  const [start,setStart] = useState("");
  const [travel,setTravel] = useState(()=>legs.map(()=>""));
  const [pause,setPause] = useState(()=>legs.slice(1).map(()=>""));
  const times = routeTimes(start,travel,pause);
  return <details>
    <summary>预计到站表</summary>
    <p className="meta-line">同一时区，手动填写每段路程时间，停留留空按零算。更改站序会清空时间。</p>
    <label>路线出发时刻 <input type="time" value={start} onChange={event=>setStart(event.target.value)}/></label>
    {legs.map(({point},index)=><div key={index}>
      {point.name}
      <label> 路上分钟 <input aria-label={`第${index+1}段路上分钟`} size={4} inputMode="numeric" value={travel[index]}
        onChange={event=>setTravel(travel.map((value,position)=>position===index?event.target.value:value))}/></label>
      {index<legs.length-1 && <label> 停留分钟 <input aria-label={`第${index+1}站停留分钟`} size={4} inputMode="numeric" value={pause[index]}
        onChange={event=>setPause(pause.map((value,position)=>position===index?event.target.value:value))}/></label>}
    </div>)}
    {times ? <output>{times.map((time,index)=><div key={index}>{time} 到达 {legs[index].point.name}</div>)}</output> :
      <small>请填出发时间和每段 1 至 9999 分钟的路程，停留可填 0 至 9999。</small>}
  </details>;
}

type Route = {origin:MapPoint;legs:RouteLeg[];points:MapPoint[];replace:(next:RouteLeg[])=>void};

/** 保存条件按行程和起点区分，只有空路线可恢复，避免误覆盖正在编辑的站序。 */
function StoredRoute({origin,legs,points,replace,plan}:Route & {plan:string}) {
  const {values,failed,change} = useLocalPairs(`travel:routes:${plan}`);
  const key = stationId(origin);
  const raw = values.get(key);
  const restored = raw && restoreLegs(origin,points,raw);
  return <div>
    <small>每个起点只保留一条站序，再次记住会替换，不保存时刻。</small>
    <Button size="small" disabled={!legs.length} onClick={()=>change(key,JSON.stringify(legs.map(leg=>stationId(leg.point))))}>记住当前路线</Button>
    {raw && <>
      {restored ? <Button size="small" disabled={!!legs.length} onClick={()=>replace(restored)}>恢复本机路线</Button> :
        <span>原地点已变化，无法恢复。</span>}
      <Button size="small" type="link" onClick={()=>change(key,"")}>忘记本机路线</Button>
    </>}
    {failed && <div role="alert">本机路线未能存取，离开页面可能丢失。</div>}
  </div>;
}

export function RoutePlanner(props:Route & {plan:string}) {
  const {origin,points,legs,replace} = props;
  const [choice,setChoice] = useState("");
  const [mode,setMode] = useState<"walk"|"car">("walk");
  const stops = legs.map(leg=>leg.point);
  const occupied = new Set([origin,...stops].map(stationId));
  const options = points.filter(point=>!occupied.has(stationId(point)) && (point.crs??"WGS84")===(origin.crs??"WGS84"));
  const candidate = options.find(point=>stationId(point)===choice);
  const suggestion = candidate && insertStop(origin,legs,candidate);
  function move(index:number,remove:boolean) {
    const next = [...stops];
    const [point] = next.splice(index,1);
    if (!remove) next.splice(index-1,0,point);
    return rebuildLegs(origin,next);
  }
  return <details className="route-planner">
    <summary>规划这条路线</summary>
    <StoredRoute {...props}/>
    {legs.length>0 && <>
      <div className="meta-line">仅编辑测距路线，不改行程。相邻站不能相同。</div>
      <ol>{stops.map((point,index)=>{
        const up = index?move(index,false):null;
        const removed = move(index,true);
        return <li key={index}>{point.name}
          <Button type="link" size="small" aria-label={`上移第${index+1}站`} disabled={!up} onClick={()=>up && replace(up)}>上移</Button>
          <Button type="link" size="small" aria-label={`删除第${index+1}站`} disabled={!removed} onClick={()=>removed && replace(removed)}>删除</Button>
        </li>;
      })}</ol>
      {!!options.length && <label>顺路加一站 <select aria-label="顺路加一站" value={candidate?choice:""} onChange={event=>setChoice(event.target.value)}>
        <option value="">选未经过的地点</option>
        {options.map(point=><option key={stationId(point)} value={stationId(point)}>{point.name}</option>)}
      </select></label>}
      {suggestion && candidate && <div>在第 {suggestion.index+1} 站前插入，直线增加约 {suggestion.extra.toFixed(2)} 公里，不代表实际绕路。
        <Button size="small" onClick={()=>{
          const next = [...stops];
          next.splice(suggestion.index,0,candidate);
          const rebuilt = rebuildLegs(origin,next);
          if (rebuilt) {replace(rebuilt);setChoice("");}
        }}>采用插站建议</Button>
      </div>}
      <ArrivalTable key={JSON.stringify(stops.map(stationId))} legs={legs}/>
      <div className="meta-line">下载文件含各站名称和精确坐标，打开导航需联网。</div>
      <select aria-label="导航方式" value={mode} onChange={event=>setMode(event.target.value==="car"?"car":"walk")}>
        <option value="walk">步行</option><option value="car">驾车</option>
      </select>
      <Button size="small" onClick={()=>downloadText("分段导航单.txt",navigationText(origin,legs,mode))}>下载分段导航单</Button>
    </>}
  </details>;
}
