import type { AgentEvent, AgentSession, AgentSnapshot, ToolEventData, WeatherContext } from "../types";

/** 同一天按 UTC 日历相加，避免在海外浏览时因为本地时区变成前一天。 */
export function dayStamp(start: string | undefined, day: number) {
  if (!start || !/^\d{4}-\d\d-\d\d$/.test(start)) return "";
  const date = new Date(start+"T00:00:00Z");
  if (!Number.isFinite(date.getTime())) return "";
  date.setUTCDate(date.getUTCDate()+day-1);
  return date.toISOString().slice(0,10);
}

export function dayForecast(weather: WeatherContext | null | undefined, date: string) {
  if (weather?.source !== "open_meteo" || !date) return;
  // 不能按索引关联，某个城市缺报时数组会缩短。
  return weather.days?.find(item => item.day === date);
}

export type ArtifactKey = "itinerary"|"context"|"budget"|"quotes"|"meals"|"photos"|"sources"|"notes"|"bookings"|"candidates"|"trace"|"thinking";
export type ArtifactItem = { tab: ArtifactKey; title: string; hint: string };
export type ToolSummary = { dining?: ToolEventData; weather?: WeatherContext; web?: ToolEventData; notes?: ToolEventData };

/** 换址前的天气、餐饮和攻略只能出现在历史轨迹。旧存档没有分界时仍展示同会话资料。 */
export function destinationEvents(events: AgentEvent[], id: string) {
  const own = events.filter(event => event.session_id === id);
  for (let i = own.length - 1; i >= 0; i--) {
    const event = own[i];
    if (event.event === "agent.destination_changed") return own.slice(i + 1);
  }
  return own;
}

/** 工具事件通常先于第一份快照到达。按会话取最新结果，避免失败后仍显示前一轮天气。 */
export function currentTools(events: AgentEvent[], id: string) {
  const latest: ToolSummary = {};
  for (const event of events) {
    if (event.session_id !== id) continue;
    // 用户可能换了城市或取消了检索。新要求发出后不继续沿用旧门店。
    if (event.event === "agent.message" && event.data.role === "user") delete latest.dining;
    if (event.event !== "agent.tool") continue;
    const data=event.data;
    if (data.tool === "weather_check") latest.weather=data.weather_context;
    else if (data.tool === "dianping_search") latest.dining=data;
    else if (data.tool === "agent_reach_search") latest.web=data;
    else if (["xhs_cli_search","xhs_http_search","xhs_mcp_search"].includes(data.tool)) latest.notes=data;
  }
  return latest;
}

/** 详情返回“123条”，列表返回“123 条评价”。统一展示，不重复追加单位。 */
export function reviewLabel(value?: string) {
  if (!value) return "";
  const number=value.trim().replace(/\s*(?:条)?评价$|条$/,"");
  return /^\d[\d,.]*万?\+?$/.test(number) ? number+" 条评价" : value;
}

/** 回读历史时同样限制门店链接，防止旧归档或模型提供站外跳转。 */
export function shopLink(url: string) {
  return /^https:\/\/www\.dianping\.com\/shop\/[a-zA-Z0-9_-]{1,80}$/.test(url) ? url : undefined;
}

/** 只呈现业务层原因。不将外部命令行的报错、凭据或未经筛选的状态文本透传到进度区。 */
export function toolHint(data: ToolEventData) {
  if (data.tool === "weather_check") {
    const weather=data.weather_context;
    if (weather?.source==="open_meteo" && weather.days?.length) return weather.summary;
    if (weather?.source==="stable_estimate") return "历史季节估算，未查询预报";
    if (weather?.source==="unavailable") return weather.summary;
    return "暂时没有可用预报";
  }
  if (data.tool === "dianping_search") {
    const result=data.dianping;
    if (result?.state==="found") return result.query.city+" · 大众点评 "+result.shops.length+" 家候选餐厅";
    if (result?.state==="login_required") return "大众点评未连接或登录已失效，请在个人中心连接";
    if (result?.state==="verification_required") return "请先在大众点评完成安全验证";
    if (result?.state==="unsupported") return "点评工具暂不支持该城市";
    if (result?.state==="empty") return "未读取到可核实的餐厅";
    return "暂时无法读取大众点评，稍后可重试";
  }
  if (data.tool === "agent_reach_search") {
    if (data.status!=="completed") return "检索服务暂不可用";
    return data.references?.length ? data.references.length+" 条参考资料" : "没有匹配的攻略";
  }
  if (data.tool.startsWith("xhs_")) {
    if (data.outcome==="not_authenticated") return "未登录，未搜索";
    if (data.outcome==="partial") return "仅读到部分笔记";
    if (data.outcome==="empty") return "没有匹配的笔记";
    if (data.notes?.length) return "已读取 "+data.notes.length+" 篇笔记";
    if (data.status!=="completed") return data.searched ? "未读取到笔记正文" : "本轮未完成检索";
  }
  return data.status==="completed" ? data.output_summary : "暂时未取得结果";
}

export function artifactItems(session:AgentSession, snapshot:AgentSnapshot|null, tools:ToolSummary) {
  const items: ArtifactItem[]=[];
  const weather=tools.weather ?? snapshot?.weather_context;
  if (snapshot?.itinerary.length) items.push({tab:"itinerary",title:"逐日行程",hint:snapshot.itinerary.length+" 天 · "+(session.stage==="completed"?"已生成":"草案")});
  if (weather) items.push({tab:"context",title:"天气预报",hint:
    weather.source==="open_meteo" && weather.days?.length ? weather.destination+" · "+weather.days.length+" 天" :
    weather.source==="stable_estimate" ? "历史季节估算" : weather.summary});
  if (tools.web) items.push({tab:"sources",title:"联网攻略",hint:toolHint(tools.web)});
  if (tools.notes) items.push({tab:"notes",title:"小红书",hint:toolHint(tools.notes)});
  const offers = session.messages.reduce((sum,m)=>sum+(m.results?.offers.length ?? 0),0);
  const quotes=snapshot ? snapshot.transport_options.length+snapshot.hotel_options.length+snapshot.attraction_options.length : 0;
  if (offers || quotes) items.push({tab:"quotes",title:"交通与住宿报价",hint:[offers && offers+" 条查价记录",quotes && quotes+" 个方案报价"].filter(Boolean).join(" · ")});
  const bookings=snapshot?.bookings.length ?? 0, reservations=session.reservations?.length ?? 0;
  if (session.stage==="completed" || bookings || reservations) items.push({tab:"bookings",title:"订单与预订",
    hint:[reservations && reservations+" 条已订记录",bookings && bookings+" 条模拟记录"].filter(Boolean).join(" · ") || "暂无订单"});
  if (snapshot?.plan_evaluation || snapshot?.selected_quote_ids.length) items.push({tab:"budget",title:"预算明细",hint:snapshot.plan_evaluation?.budget_status==="over_budget"?"需要调整预算":"查看费用与取舍"});
  if (tools.dining) items.push({tab:"meals",title:"餐饮推荐",hint:toolHint(tools.dining)});
  else if (snapshot?.meal_recommendations.length) items.push({tab:"meals",title:"餐饮推荐",hint:snapshot.meal_recommendations.length+" 条用餐建议"});
  if (snapshot?.photo_spots.length) items.push({tab:"photos",title:"拍照地点",hint:snapshot.photo_spots.length+" 个地点"});
  if (snapshot?.candidate_plans.length) items.push({tab:"candidates",title:"方案对比",hint:snapshot.candidate_plans.length+" 个备选方案"});
  return items;
}
