import {useEffect,useRef,useState} from "react";
import {readShelf,changed} from "../coach/store";
import {allowDefaultCity,defaultOrigin,locateCity,noOrigin,type OriginChoice} from "../origin";

/** 只有新建页自动填入起点。已有对话不自动改写答案或触发定位。 */
export function useOrigin(home:boolean,text:string){
  const [value,set]=useState<OriginChoice>(noOrigin);
  const [busy,wait]=useState(false);
  const [hint,explain]=useState("");
  const order=useRef(0);
  const manual=useRef(false);
  const pending=useRef<Promise<OriginChoice>|undefined>(undefined);
  const current=useRef(noOrigin);
  const eligible=allowDefaultCity(text);

  function apply(choice:OriginChoice){
    current.current=choice;
    set(choice);
    wait(false);
    pending.current=undefined;
  }
  function type(city:string){
    // 清空也是用户的明确操作，此后不能再用异步定位或档案变化填回来。
    ++order.current;
    manual.current=true;
    explain("");
    apply({city,source:"manual"});
  }
  // 仅用户在顶栏点击重新定位时才再次申请，原城市始终可手动覆盖。
  async function locate(){
    const id=++order.current;
    wait(true);explain("");
    const task=locateCity().then((city):OriginChoice=>({city,source:"browser"})).catch(()=>{
      if(id===order.current)explain(current.current.city?"定位失败，已保留原城市":"定位失败，请手填城市");
      return current.current;
    });
    pending.current=task;
    const result=await task;
    if(id===order.current){
      if(result.source==="browser")manual.current=true;
      apply(result);
    }
  }
  useEffect(()=>{
    if(!home){manual.current=false;apply(noOrigin);explain("");return;}
    function sync(){
      if(manual.current || window.location.hash.startsWith("#/plans/"))return;
      const id=++order.current;
      apply(noOrigin);explain("");
      if(!eligible)return;
      try{
        const {current:row}=readShelf();
        if(row && (!row.profile.enabled || row.trips.draft?.ignore))return;
        const active=()=>order.current===id;
        const auto=row?.details?.location!==false;
        const origin=row?.details?.origin||"";
        wait(!origin && auto);
        pending.current=defaultOrigin(origin,auto,active).then(result=>{
          if(active())apply(result);
          return result;
        });
      }catch{/* 无法确定本机授权状态时不自动查询。 */}
    }
    function storage(event:StorageEvent){if(!event.key||event.key==="travel:coach:v1"||event.key==="travel:active-profile:v1")sync();}
    sync();
    window.addEventListener(changed,sync);
    window.addEventListener("storage",storage);
    return ()=>{order.current++;window.removeEventListener(changed,sync);window.removeEventListener("storage",storage);};
  },[home,eligible]);

  async function ready(){
    // 立即发送时复用已在途的定位，不重复发请求。已有明确起点时无需等定位。
    if(!eligible)return noOrigin;
    // 用户未操作浏览器授权框时也能继续规划，不能无限阻塞发送。
    if(pending.current)await pending.current;
    return current.current;
  }
  return {value,busy,hint,type,locate,ready};
}
