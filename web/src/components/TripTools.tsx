import { Deals } from "../deals/Deals";
import { PlanningLab } from "../planning/PlanningLab";
import { useState } from "react";
import { Button, Drawer } from "antd";
import { PlusOutlined } from "@ant-design/icons";
import { TravelPreferences } from "./TravelPreferences";
import { RouteBeforePlanning } from "./PlanAdjustments";
import { RequestTools } from "./RequestTools";

/** 只在用户需要时打开辅助输入。所有结果回到同一个草稿，不自动发送给模型。 */
export function TripTools({text,change}:{text:string;change:(value:string)=>void}){
  const [open,show]=useState(false);
  return <>
    <Button type="text" icon={<PlusOutlined/>} onClick={()=>show(true)} aria-expanded={open}>规划工具</Button>
    <Drawer title="规划工具" open={open} width="min(460px,100vw)" onClose={()=>show(false)}
      extra={<Button type="text" onClick={()=>show(false)}>返回草稿</Button>}>
      <div className="planning-tools">
        <Deals onDraft={fact=>{change([text,fact].filter(Boolean).join("\n"));show(false)}}/>
        <PlanningLab text={text} change={change}/>
        <TravelPreferences text={text} change={change}/>
        <RequestTools text={text} change={change}/>
        <RouteBeforePlanning onUse={fact=>change([text,fact].filter(Boolean).join("\n"))}/>
        {text&&<section><strong>当前草稿</strong><p>{text}</p></section>}
      </div>
    </Drawer>
  </>;
}
