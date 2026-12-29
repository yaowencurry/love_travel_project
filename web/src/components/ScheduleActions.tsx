import { useEffect, useState } from "react";
import { createPortal, flushSync } from "react-dom";
import { Button } from "antd";
import { dayText } from "../selectors/dayDownload";
import { syncDayTitle } from "../selectors/dayTitle";
import type { AgentSession, DayPlan } from "../types";

type DatedDay = {day:DayPlan;date?:{iso:string}};

/** 取设备当地的日历日期，避免直接读取 UTC 导致午夜前后跳错一天。 */
function localDay() {
  const now = new Date();
  return [now.getFullYear(),String(now.getMonth()+1).padStart(2,"0"),String(now.getDate()).padStart(2,"0")].join("-");
}

/** 跨午夜或从后台恢复时重算今天。查找范围包括被日期与关键词过滤掉的行程日。 */
export function TodayAction({days,show}:{days:DatedDay[];show:(value:string)=>void}) {
  const [today,setToday] = useState(localDay);
  useEffect(()=>{
    let timer:number;
    function refresh() {
      window.clearTimeout(timer);
      if (document.hidden) return;
      setToday(localDay());
      const midnight = new Date();
      midnight.setHours(24,0,0,0);
      timer = window.setTimeout(refresh,Math.max(1,midnight.valueOf()-Date.now()));
    }
    refresh();
    document.addEventListener("visibilitychange",refresh);
    return ()=>{
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange",refresh);
    };
  },[]);
  const match = days.find(item=>item.date?.iso===today);
  if (!match || days.length<2) return null;
  return <Button type="link" size="small" title={`设备日期 ${today}，清除搜索并切到当天`}
    onClick={()=>show(String(match.day.day))}>只看今天</Button>;
}

/** 仅点击打印时生成纯文本副本，避免普通浏览器打印或其他标签页误用当前筛选。 */
export function PrintSchedule({session,days}:{session:AgentSession;days:DatedDay[]}) {
  const [pages,setPages] = useState<string[]>([]);
  const [failed,setFailed] = useState(false);
  useEffect(()=>{
    const reset = ()=>setPages([]);
    window.addEventListener("afterprint",reset);
    return ()=>window.removeEventListener("afterprint",reset);
  },[]);
  function print() {
    // 打印对话框会暂停页面，必须先让 React 将筛选后的内容插入文档。
    setFailed(false);
    // 不支持打印隔离样式时拒绝输出，避免误印页面上其他日期及个人资料。
    if (!CSS.supports("selector(body:has(>.print-itinerary))")) return setFailed(true);
    flushSync(()=>setPages(days.map(({day,date})=>{
      // 只校正系统生成的日期前缀，不改归档和活动正文。
      const copy = date ? {...day,title:syncDayTitle(day.title,date.iso)} : day;
      return dayText(session,copy,date?.iso);
    })));
    try {
      window.print();
    } catch {
      setPages([]);
      setFailed(true);
    }
  }
  return <>
    <Button type="link" size="small" disabled={!days.length} onClick={print}>打印筛选日程</Button>
    {!!days.length && <small className="meta-line">含匹配的 {days.length} 天完整活动，正文可能含价格与地址。</small>}
    {failed && <span role="alert">当前浏览器无法打印筛选结果，请改用当天日程下载。</span>}
    {!!pages.length && createPortal(<div className="print-itinerary">
      {pages.map((page,index)=><article key={index}>{page}</article>)}
    </div>,document.body)}
  </>;
}
