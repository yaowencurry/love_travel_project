import { useEffect, useRef, useState } from "react";
import { Button } from "antd";
import type { MapPoint } from "../types";

export type ActivityRow = {key:string; original:string; text:string; place:MapPoint|null; departure:string|null};
type Segment = {start:ActivityRow;end:ActivityRow};
type Estimate = {km:number;minutes:number};
function adjacent(rows:ActivityRow[]) {
  return rows.slice(1).map((end,i)=>({start:rows[i],end}));
}
function identity(s:Segment) {return s.start.original+"→"+s.end.original;}

// 公共路段对差额的贡献为零。只计算被移除和新增的有向路段。
export function RouteComparison({rows}:{rows:ActivityRow[]}) {
  const positions=new Map(rows.map((r,i)=>[r.key,i]));
  const before=adjacent([...rows].sort((a,b)=>positions.get(a.original)!-positions.get(b.original)!));
  const after=adjacent(rows);
  const unique=(a:Segment[],b:Segment[])=>a.filter(x=>!b.some(y=>identity(y)===identity(x)));
  const groups=[unique(before,after),unique(after,before)];
  const payload=JSON.stringify(groups.map(g=>g.map(({start,end})=>start.place && end.place ? {start:start.place,end:end.place}:null)));
  const [est,setEst]=useState<(Estimate|null)[][]>();const [attempt,setAttempt]=useState(0);
  // 缓存仅属于本次预览；重试只补算失败路段，关闭预览后即释放。
  const successful=useRef(new Map<string,Estimate>());
  useEffect(()=>{
    const abort=new AbortController();setEst(undefined);
    const pairs:({start:MapPoint;end:MapPoint}|null)[][]=JSON.parse(payload);
    // 一条查询失败仍展示其他路段，只在两侧全部可核实时计算总差额。
    async function load(){
      const result:(Estimate|null)[][]=[];
      for(const group of pairs){
        const entries=[];
        for(const pair of group){
          if(abort.signal.aborted)return;
          if(!pair){entries.push(null);continue;}
          const key=JSON.stringify(pair);
          const cached=successful.current.get(key);
          if(cached){entries.push(cached);continue;}
          try{
            const r=await fetch("/api/map/drive",{method:"POST",signal:abort.signal,headers:{"Content-Type":"application/json"},body:JSON.stringify(pair)});
            const estimate:Estimate|null=r.ok?await r.json():null;
            if(estimate && !abort.signal.aborted)successful.current.set(key,estimate);
            entries.push(estimate);
          }catch{entries.push(null);}
        }
        result.push(entries);
      }
      if(!abort.signal.aborted)setEst(result);
    }
    void load();return ()=>abort.abort();
  },[payload,attempt]);
  const complete=est && est.every(g=>g.every(Boolean));
  const total=(i:number,k:keyof Estimate)=>est?.[i].reduce((n,x)=>n+(x?.[k]??0),0)??0;
  const delta=(v:number,u:string)=>v===0?u+"相同":(v>0?"增加 ":"减少 ")+Math.abs(v)+" "+u;
  return <section className="route-compare" aria-label="车程变化">
    <h4>车程变化</h4>
    <p role="status">{!est?"正在核算变化的路段…":complete?delta(Math.round((total(1,"km")-total(0,"km"))*10)/10,"公里")+" · "+delta(total(1,"minutes")-total(0,"minutes"),"分钟"):"部分路段待核对，暂无法计算总差额。"}</p>
    <details><summary>查看计算路段</summary>{groups.map((g,i)=><div key={i}><b>{i?"调整后":"调整前"}</b>{g.map((s,j)=><p key={identity(s)}>{s.start.place?.name.split(" · ")[0]??"地点待补"} → {s.end.place?.name.split(" · ")[0]??"地点待补"}<br/>{est?.[i][j] ? est[i][j]!.km+" 公里 · "+est[i][j]!.minutes+" 分钟" : !s.start.place||!s.end.place?"请先补充时段地点":est?"查询失败":"正在查询"}</p>)}</div>)}</details>
    {est && groups.some((g,i)=>g.some((s,j)=>s.start.place && s.end.place && !est[i][j])) && <Button onClick={()=>setAttempt(x=>x+1)}>重查车程</Button>}
  </section>;
}
