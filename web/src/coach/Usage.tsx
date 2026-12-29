import {useEffect,useState} from "react";
import {editLocal,readShelf,changed} from "./store";
import {fetchPlanDetail} from "../api";
import {labels} from "./context";
import type {AgentSession} from "../types";

/** 仅展示当前档案实际返回的类别，不能把敏感内容或档案名写进公共事件和归档。 */
export function Usage({session}:{session:AgentSession}){
  const [,refresh]=useState(0);
  useEffect(()=>{
    const sync=()=>refresh(n=>n+1);
    window.addEventListener(changed,sync);
    window.addEventListener("storage",sync);
    return ()=>{window.removeEventListener(changed,sync);window.removeEventListener("storage",sync);};
  },[]);
  // 完成事件可能早于需求字段到达。只回读本档案主动创建并授权记录的这条行程。
  useEffect(()=>{
    if(session.stage!=="completed")return;
    let cancelled=false;
    async function remember(){
      const {current,shelf}=readShelf();
      const d=current?.details;
      if(!current?.profile.enabled || current.trips[session.id]?.ignore || !d?.history ||
        !current.pendingHistory?.includes(session.id)) return;
      const {session:saved}=await fetchPlanDetail(session.id);
      const destination=saved.trip_request?.destination;
      const days=saved.snapshots.at(-1)?.itinerary.length;
      if(cancelled || saved.stage!=="completed" || !destination || !days || destination.length>80) return;
      editLocal(shelf.rev,current.profile.name,row=>{
        row.details={...d,past:[{id:session.id,destination,days},...d.past].slice(0,40)};
        row.pendingHistory=row.pendingHistory?.filter(id=>id!==session.id);
      });
    }
    void remember().catch(()=>{/* 暂时不可读时保留资格，下次打开这条行程可重试。 */});
    return ()=>{cancelled=true;};
  },[session.id,session.stage]);
  try{
    const {current}=readShelf();
    const used=current?.used?.[session.id];
    if(!used?.length || !current?.profile.enabled || current.trips[session.id]?.ignore)return null;
    return <details className="context-usage"><summary>本轮使用的资料 · {used.length}</summary>
      <p>{used.map(t=>labels[t]).join("、")}</p>
      <p>可在顶部旅行记忆中修改，或直接回复更正本次安排。</p></details>;
  }catch{return null;}
}
