import type {RouteReference, RouteServices} from "../types";

/** 保留供应商给出的金额单位。不给无链接、无日期或无库存的候选伪造预订按钮。 */
function Entry({item}:{item:RouteReference}) {
  return <div className="route-reference">
    <b>{item.name}</b>
    {item.reason && <span>{item.reason}</span>}
    <span>{item.detail}</span>
    {item.url ? <a href={item.url} target="_blank" rel="noopener noreferrer">{item.source} · 查看来源 ↗</a>
      : <small>来源 · {item.source}</small>}
  </div>;
}

/** 按游览日展示餐次与门票。住宿和缺少相对位置的同城备选只展示一次，避免跨天重复。 */
export function RouteReferences({data,day}:{data:RouteServices; day:number}) {
  const tickets=data.tickets.filter(ticket=>ticket.day===day);
  const meals = data.meals?.filter(meal => meal.day === day) ?? [];
  const stamp=new Date(data.checked).toLocaleString("zh-CN",{timeZone:"Asia/Shanghai",hour12:false});
  return <section className="route-references" aria-label="吃住与门票参考">
    {day===1 && data.stay_note && <div>
      <strong>住宿 · 全程</strong>
      <p>{data.stay_note}</p>
      {data.stays.map((r,i)=><Entry key={i} item={r}/>)}
    </div>}
    {meals.length > 0 && <div className="route-meals">
      <strong>当天用餐</strong>
      <p>{data.dining_note}</p>
      {meals.map(meal => <section key={meal.meal} aria-label={meal.meal === "lunch" ? "午餐" : "晚餐"}>
        <strong>{meal.meal === "lunch" ? "午餐" : "晚餐"}</strong>
        <p>{meal.context}</p>
        {meal.options.map(item => <Entry key={item.url ?? item.name} item={item}/>)}
      </section>)}
    </div>}
    {day === 1 && !data.meals?.length && data.dining_note && <div>
      <strong>餐饮 · 同城备选</strong>
      <p>{data.dining_note}</p>
      {data.dining.map((r,i)=><Entry key={i} item={r}/>)}
    </div>}
    {(tickets.length>0 || data.ticket_note) && <div>
      <strong>当天门票</strong>
      {tickets.map(t=>t.offer ? <Entry key={t.place} item={t.offer}/> :
        <p key={t.place}>{t.place} · 未核实票价</p>)}
      {data.ticket_note && <p>{data.ticket_note}</p>}
    </div>}
    <small>北京时间 {stamp} 查询 · 参考价未计入实际支出</small>
  </section>;
}
