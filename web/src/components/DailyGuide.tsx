import { RouteReferences } from "./RouteReferences";
import { RightOutlined } from "@ant-design/icons";
import { Drawer } from "antd";
import { useState } from "react";
import { mealLabel } from "../selectors/agentSelectors";
import { dailyMeals, dailyStays } from "../selectors/dailyGuide";
import type { AgentSnapshot, DayPlan, Reservation } from "../types";

/** 名称和片区直接显示在卡片上。详细理由和注意事项按需查看，不额外发起模型或查价请求。 */
export function DailyGuide({snapshot, day, date, records}: {
  snapshot: AgentSnapshot; day: DayPlan; date: string; records: Reservation[];
}) {
  const [open,show] = useState(false);
  const meals = dailyMeals(snapshot.meal_recommendations,day.day);
  const stays = dailyStays(snapshot,day,date,records);

  return <div className="trip-guide">
    {snapshot.travel_services && <RouteReferences data={snapshot.travel_services} day={day.day}/>}
    {meals.length ? <button type="button" className="trip-slot" aria-label={"查看第"+day.day+"天餐饮建议"}
      onClick={()=>show(true)}>
      <span><b>餐饮</b></span>
      <span className="trip-guide-list">
        {meals.map((meal,i)=><span className="trip-guide-line" key={i}>
          <span>{mealLabel(meal.meal_type)}</span>
          <span>{meal.name}{meal.area && !meal.name.includes(meal.area) && <em> · {meal.area}</em>}</span>
        </span>)}
      </span>
      <RightOutlined/>
    </button> : snapshot.travel_services?.dining_note ? null : <div className="trip-slot"><span><b>餐饮</b></span><span className="meta-line">暂无单独的用餐建议</span></div>}
    {stays.length>0 && (!snapshot.travel_services?.stay_note || stays.some(s=>s.label)) && <div className="trip-slot">
      <span><b>住宿</b></span>
      <span className="trip-guide-list">{stays.map((stay,i)=>
        <span key={i} className={stay.label ? "trip-guide-line" : "meta-line"}>
          {stay.label && <span>{stay.label}</span>}
          <span>{stay.name}{stay.detail && <small>{stay.detail}</small>}</span>
        </span>)}</span>
    </div>}
    <Drawer title={"第 "+day.day+" 天 · 餐饮建议"} open={open} onClose={()=>show(false)}
      width="min(420px,100vw)">
      {meals.map((meal,i)=><section className="trip-meal-detail" key={i}>
        <strong>{mealLabel(meal.meal_type)} · {meal.name}</strong>
        <div className="meta-line">{[meal.area,meal.kid_friendly && "适合儿童"].filter(Boolean).join(" · ")}</div>
        {meal.why_fit && <p>{meal.why_fit}</p>}
        {meal.notes && <p>{meal.notes}</p>}
      </section>)}
    </Drawer>
  </div>;
}
