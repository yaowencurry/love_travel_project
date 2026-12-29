import { useState } from "react";
import { Button } from "antd";
import type { AgentSession, MapPoint } from "../types";
import { tripLocations, mapNavigation } from "../selectors/mapNavigation";
import { expenseSum } from "../selectors/expenseSum";
import { useLocalPairs } from "../hooks/useLocalPairs";
import { downloadText } from "../downloadText";

type Place = {key:string;point:MapPoint;number:number};
type List = {places:Place[]};
type Saved = List & ReturnType<typeof useLocalPairs>;

/** 状态只表示用户意愿，不影响按时段保存的出游打卡。 */
function Wishes({places,values,change}:Saved) {
  const [filter,setFilter] = useState("");
  const statuses = ["想去","去过"];
  const matches = places.filter(place=>!filter || values.get(place.key)===filter);
  return <>
    <select aria-label="查看游玩状态" value={filter} onChange={event=>setFilter(event.target.value)}>
      <option value="">全部地点</option>{statuses.map(status=><option key={status}>{status}</option>)}
    </select>
    <output>{statuses.map(status=>`${status} ${places.filter(place=>values.get(place.key)===status).length} 处`).join(" · ")}</output>
    {!matches.length && <small>没有匹配的地点，切回全部地点可添加。</small>}
    {matches.map(({point,key,number})=><div key={key}>{point.name}
      <select aria-label={`第${number}处游玩状态`} value={values.get(key) ?? ""} onChange={event=>change(key,event.target.value)}>
        <option value="">未标记</option>{statuses.map(status=><option key={status}>{status}</option>)}
      </select>
    </div>)}
  </>;
}

/** 编辑列表顺序不变，排名在单独的副本上生成，未评分者不进入均值。 */
function Ratings({places,values,change}:Saved) {
  const ranked = places.map(place=>({...place,stars:Number(values.get(place.key))}))
    .filter(place=>Number.isInteger(place.stars) && place.stars>=1 && place.stars<=5)
    .sort((left,right)=>right.stars-left.stars);
  return <>
    {places.map(({point,key,number})=><div key={key}>{point.name}
      <select aria-label={`第${number}处评分`} value={values.get(key) ?? ""} onChange={event=>change(key,event.target.value)}>
        <option value="">未评分</option>
        {[1,2,3,4,5].map(stars=><option key={stars} value={stars}>{stars} 星</option>)}
      </select>
    </div>)}
    <output>{ranked.length?`已评 ${ranked.length} 处 · 平均 ${(ranked.reduce((sum,row)=>sum+row.stars,0)/ranked.length).toFixed(1)} 星`:"还没有评分"}</output>
    <ol>{ranked.map(({key,point,stars})=><li key={key}>{stars} 星 · {point.name}</li>)}</ol>
  </>;
}

/** 下载和抽签各自独立选择，不从偏好或评分自动推导要对外分享的名单。 */
function PickPlaces({places,share}:List & {share:boolean}) {
  const [selected,setSelected] = useState<string[]>([]);
  const [last,setLast] = useState("");
  const matches = places.filter(place=>selected.includes(place.key));
  const drawn = matches.find(place=>place.key===last);
  function draw() {
    const pool = matches.filter(place=>place.key!==last);
    setLast(pool[Math.floor(Math.random()*pool.length)].key);
  }
  function download() {
    const contents = matches.map(({point})=>`${point.name}\n${mapNavigation(point,"walk")}`).join("\n\n");
    downloadText("同行地点单.txt",contents);
  }
  return <>
    <p className="meta-line">{share?"文件包含所选地点名称和精确坐标的高德步行链接，转发前请核对。":"至少勾两处，连续两次不会抽到同一站。"}</p>
    {places.map(({key,point,number})=><div key={key}><label>
      <input type="checkbox" aria-label={`${share?"分享":"候选"}第${number}处`} checked={selected.includes(key)} onChange={event=>{
        setSelected(event.target.checked?[...selected,key]:selected.filter(item=>item!==key));
        setLast("");
      }}/> {point.name}
    </label></div>)}
    {share ? <Button size="small" disabled={!matches.length} onClick={download}>下载同行地点单</Button> :
      <Button size="small" disabled={matches.length<2} onClick={draw}>抽一站</Button>}
    {!share && drawn && <><output>{drawn.point.name}</output>
      <a href={mapNavigation(drawn.point,"walk")} target="_blank" rel="noreferrer">核对步行路线</a></>}
  </>;
}

/** 空白保留为未知，允许明确填写 0 元。上限含边界，停留时间不包含交通。 */
function VisitLimits({places,values,change}:Saved) {
  const [minutes,setMinutes] = useState("");
  const [limit,setLimit] = useState("");
  const duration = (value:string)=>/^\d{1,4}$/.test(value) && Number(value)>0 ? Number(value) : NaN;
  const cap = expenseSum(limit).amount;
  const ready = Number.isFinite(duration(minutes)) && cap!==undefined;
  const fits = places.filter(({key})=>{
    const price = expenseSum(values.get(`price/${key}`) ?? "").amount;
    return price!==undefined && cap!==undefined && price<=cap && duration(values.get(`duration/${key}`) ?? "")<=duration(minutes);
  });
  return <>
    <p className="meta-line">填写预计停留和花费，免费请填 0。缺少任一项不参与筛选，未含往返时间。</p>
    {places.map(({key,point,number})=><div key={key}>{point.name}
      <label> 分钟 <input size={5} inputMode="numeric" aria-label={`第${number}处停留分钟`} value={values.get(`duration/${key}`) ?? ""}
        onChange={event=>change(`duration/${key}`,event.target.value)}/></label>
      <label> 元 <input size={7} inputMode="decimal" aria-label={`第${number}处预计花费`} value={values.get(`price/${key}`) ?? ""}
        onChange={event=>change(`price/${key}`,event.target.value)}/></label>
    </div>)}
    <label>可用时间（分钟）<input inputMode="numeric" size={5} value={minutes} onChange={event=>setMinutes(event.target.value)}/></label>
    <label>花费上限（元）<input inputMode="decimal" size={7} value={limit} onChange={event=>setLimit(event.target.value)}/></label>
    {!ready ? <small>请填写 1 至 9999 分钟及非负上限，金额最多两位小数。</small> :
      fits.length ? <ul>{fits.map(({key,point})=><li key={key}>{point.name}</li>)}</ul> : <output>没有符合条件的地点</output>}
  </>;
}

export function PlaceBook({session}:{session:AgentSession}) {
  const [mode,setMode] = useState("心愿清单");
  const memory = useLocalPairs(`travel:visits:${session.id}`);
  const ratings = useLocalPairs(`travel:ratings:${session.id}`);
  const costs = useLocalPairs(`travel:visit-estimates:${session.id}`);
  const places = tripLocations(session).map((point,index)=>({
    point,number:index+1,key:JSON.stringify([point.crs ?? "WGS84",point.lon,point.lat,point.name]),
  }));
  if (!places.length) return null;
  const panels = [
    {name:"心愿清单",body:<Wishes places={places} {...memory}/>},
    {name:"我的评分",body:<Ratings places={places} {...ratings}/>},
    {name:"抽取下一站",body:<PickPlaces places={places} share={false}/>},
    {name:"按时间和花费挑地点",body:<VisitLimits places={places} {...costs}/>},
    {name:"同行地点单",body:<PickPlaces places={places} share/>},
  ];
  return <details className="place-book">
    <summary>旅行地点簿</summary>
    <p className="meta-line">同坐标地点合并展示。心愿、评分和各站估算仅保存在本机。</p>
    <select aria-label="地点簿工具" value={mode} onChange={event=>setMode(event.target.value)}>
      {panels.map(panel=><option key={panel.name}>{panel.name}</option>)}
    </select>
    {[memory,ratings,costs].some(record=>record.failed) && <div role="alert">部分本机记录无法存取，离开页面可能丢失更改。</div>}
    <div key={mode}>{panels.find(panel=>panel.name===mode)?.body}</div>
  </details>;
}
