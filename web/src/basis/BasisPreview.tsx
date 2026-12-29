import { WeatherDetails } from "../components/WeatherDetails";
import type { WeatherContext } from "../types";
import { ExamplePicker } from "./ExamplePicker";
import {useEffect,useRef,useState} from "react";
import {Button,Drawer,Spin} from "antd";
import {loadBasis,type BasisSignal,type PriorBudget} from "./api";
import "./preview.css";

/** 预览只解释当前输入。即使不打开，正式发送时也会在服务端融合本轮和之前的用户约束。 */
export function BasisPreview({text,change}:{text:string;change:(next:string)=>void}){
 const [open,show]=useState(false);
 const [loading,wait]=useState(false);
 const [error,display]=useState("");
 const [weather,setWeather]=useState<WeatherContext>();
 const [items,setItems]=useState<BasisSignal[]>([]);
 const [undo,remember]=useState<{before:string;after:string}>();
 // 仅当用户在原草稿后直接追加完整示例时沿用模型已核过的金额。手动重写后不补旧条件。
 const budget=useRef<PriorBudget|undefined>(undefined);
 const active=useRef<AbortController | null>(null);
 useEffect(()=>()=>active.current?.abort(),[]);
 async function refresh(){
  active.current?.abort();
  const request=new AbortController();
  active.current=request;
  show(true);wait(true);display("");setItems([]);setWeather(undefined);
  try{
   const previous=undo?.after===text&&undo.before===budget.current?.text?budget.current:undefined;
   const results=await loadBasis(text,request.signal,previous);
   if(!request.signal.aborted){budget.current=results.budget;setItems(results.signals);setWeather(results.weather)}
  }catch(err){
   if(!request.signal.aborted)display(err instanceof Error?err.message:"暂时无法预览，请稍后再试。");
  }finally{if(!request.signal.aborted)wait(false)}
 }
 function close(){active.current?.abort();show(false)}
 if(!text.trim())return null;
 return <div className="basis-entry">
   <button type="button" aria-label="预览规划依据" title="用当前模型核对草稿，不创建行程" onClick={refresh}>预览规划依据 <span aria-hidden>›</span></button>
   <Drawer title="规划依据" width="min(480px,100vw)" open={open} onClose={close}
    extra={<Button type="text" onClick={close}>返回编辑</Button>}
    footer={undo?.after===text?<Button type="text" onClick={()=>{change(undo.before);remember(undefined)}}>撤回补充</Button>:null}>
    <p className="basis-intro">本次预览使用当前模型，不创建行程。跨城可写“明天出发，第一天杭州，第二天苏州”。生成日程后，出发前 72 小时内自动复查天气，可写“不要联网”跳过。</p>
    {loading?<div role="status"><Spin size="small"/> 正在核对行程条件和天气…</div>:error?
      <div role="alert">{error} <Button onClick={refresh}>重试预览</Button></div>:
      <div className="basis-results">
       {weather && <WeatherDetails weather={weather} />}
       {!items.length&&!weather&&<p>尚无可直接核算的条件。你也可以直接发送。</p>}
       <ExamplePicker text={text} insert={example=>{
         const after=text+"\n"+example;
         remember({before:text,after});
         change(after);
         close();
       }}/>
       {items.map((item,i)=>{
         const line="【规划依据·"+item.title+"】"+item.detail;
         const included=text.split("\n").includes(line);
         return <section key={item.title} className="basis-item" data-kind={item.kind}>
          {items[i-1]?.section!==item.section&&<small>{item.section}</small>}
          <strong>{item.title}</strong><p>{item.detail}</p>
          <Button type="link" disabled={included} onClick={()=>{
           const after=text+"\n"+line;remember({before:text,after});change(after);
          }}>{included?"已补充":"补充到草稿"}</Button>
         </section>
       })}
      </div>}
   </Drawer>
 </div>;
}
