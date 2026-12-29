import { useState } from "react";
import { Button, Drawer } from "antd";
import { TripCard } from "./TripCard";
import { PlanAdjustments } from "./PlanAdjustments";
import { Replan } from "../companion/Replan";
import type { AgentSession } from "../types";

/** 对话直接展示逐日行程。编辑器、预订和随行助手仍绑定同一份归档。 */
export function TravelResult({session,title,onCopy,onReplan,onSaved}:{
  session:AgentSession;title:string;onCopy:(id:string)=>void;onReplan:(text:string)=>void;
  onSaved:(session:AgentSession)=>void;
}){
  const [open,show]=useState(false);
  return <>
    <PlanAdjustments session={session} onSaved={onSaved} onOpenCopy={onCopy}
      renderCard={(edit,busy)=><TripCard session={session} title={title} edit={edit} busy={busy} open={()=>show(true)}/>}/>
    <Drawer title="旅行手记" width="min(900px,100vw)" open={open} onClose={()=>show(false)}
      extra={<Button type="text" onClick={()=>show(false)}>返回对话</Button>}>
      <Replan.Provider value={text=>{show(false);onReplan(text);}}>
        <PlanAdjustments session={session} onOpenCopy={id=>{show(false);onCopy(id);}} onSaved={onSaved}/>
      </Replan.Provider>
    </Drawer>
  </>;
}
