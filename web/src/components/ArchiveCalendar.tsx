import { useState } from "react";
import dayjs from "dayjs";
import { Button } from "antd";
import type { RecentPlan } from "../types";
import { archiveMonth, openRanges, planDirectory } from "../selectors/archiveMonth";
import { downloadText } from "../downloadText";

/** 月历、冲突和空档使用同一份筛选结果。随机翻看和下载覆盖全部匹配月份。 */
export function ArchiveCalendar({plans,open}:{plans:RecentPlan[];open:(id:string)=>void}) {
  const [month,choose]=useState(()=>dayjs().format("YYYY-MM"));
  const [date,select]=useState("");
  const [mode,show]=useState("day");
  const [minimum,limit]=useState("2");
  const [random,pick]=useState("");
  const days=archiveMonth(month,plans);
  const conflicts=days.filter(day=>day.plans.length>1);
  const gaps=openRanges(days,Number(minimum));
  const selected=days.find(day=>day.date===date);
  const chosen=plans.find(plan=>plan.id===random);
  function shuffle() {
    const others=plans.filter(plan=>plan.id!==random);
    if (others.length) pick(others[Math.floor(Math.random()*others.length)].id);
  }
  function link(plan:RecentPlan) {
    return <Button key={plan.id} type="link" onClick={()=>open(plan.id)}>{plan.title}</Button>;
  }
  return <details className="archive-calendar">
    <summary>计划月历与回顾</summary>
    <p>仅统计当前筛选的计划日期。备选方案也会计入，未排期的行程不占日期。</p>
    <label>计划月份<input type="month" value={month} onChange={event=>{choose(event.target.value);select("")}}/></label>
    {days.length>0 && <>
      <div className="month-cells">
        {Array.from("一二三四五六日",label=><span key={label}>{label}</span>)}
        {days.map((item,index)=><button key={item.date} type="button" style={index?undefined:{gridColumnStart:item.weekday+1}}
          aria-label={item.date} aria-pressed={item.date===date && mode==="day"} data-count={Math.min(2,item.plans.length)}
          onClick={()=>{select(item.date);show("day")}}>{index+1}{item.plans.length>0 && <small>{item.plans.length}份</small>}</button>)}
      </div>
      <Button size="small" onClick={()=>show("conflicts")}>检查撞期</Button>
      <Button size="small" onClick={()=>show("gaps")}>寻找空档</Button>
      {mode==="day" && selected && <output>{date}{selected.plans.length?selected.plans.map(link):" · 暂无计划"}</output>}
      {mode==="conflicts" && <output>{conflicts.length?conflicts.map(item=><div key={item.date}>
        {item.date}{item.plans.map(link)}</div>):"本月没有重叠计划"}</output>}
      {mode==="gaps" && <>
        <label>至少连续天数<input type="number" min={1} max={31} value={minimum} onChange={event=>limit(event.target.value)}/></label>
        <output>{!/^(?:[1-9]|[12]\d|3[01])$/.test(minimum)?"请填 1 至 31 的整数":gaps.join("\n")||"没有符合条件的月内空档"}</output>
      </>}
    </>}
    <p>当前筛选共 {plans.length} 份，以下操作不限月份。</p>
    <Button disabled={!plans.length || (mode==="random" && plans.length===1 && !!chosen)} onClick={()=>{shuffle();show("random")}}>
      {mode==="random" && chosen?"换一份":"随机翻看"}
    </Button>
    {mode==="random" && chosen && <output>{link(chosen)}{chosen.date_range?.start||"日期待定"}</output>}
    <Button disabled={!plans.length} onClick={()=>downloadText("行程目录.txt",planDirectory(plans))}>下载行程目录</Button>
    <small>仅包含标题和日期，分享前请检查标题。</small>
  </details>;
}
