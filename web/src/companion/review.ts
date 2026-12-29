import { type Mission, cents, yuan } from "./model";

/** 出发前检查。每个策略只派生待办，不写入归档。 */
export const review:Mission[]=[
  // 比较要求和实际排期，优先处理遗漏或多出的日期。
  {title:"核对天数", action:"核完日期", purpose:"比较要求和实际排期，优先处理遗漏或多出的日期。",
    fields:[],
    plan:(c)=>{
      if(!c.req) return "缺少原始天数，请先核对出行日期";
      const delta=c.days.length-c.req.days;
      return [delta?(delta>0?"多排 ":"少排 ")+Math.abs(delta)+" 天，原要求 "+c.req.days+" 天，当前 "+c.days.length+" 天。请先核对往返日期。":"天数相符，核对首末日可玩时间。",
       ...c.days.slice(c.req.days).map(d=>"核对额外日程 · 第"+d.day+"天 "+d.title)];
    }},
  // 跨天比对整段活动，保留第一次，指明后面需要替换的时段。
  {title:"找重复活动", action:"核完重复项", purpose:"跨天比对整段活动，保留第一次，指明后面需要替换的时段。",
    fields:[],
    plan:(c)=>{
      const seen=new Map<string,string>(), actions:string[]=[];
      for(const s of c.slots){
        if(!s.text) continue;
        const first=seen.get(s.text);
        if(first) actions.push(s.label+" 与 "+first+" 相同，确认是否替换："+s.text);
        else seen.set(s.text,s.label);
      }
      return actions.length?actions:"没有完全相同的活动";
    }},
  // 找出写了活动却没有定位的时段，给出定位前要核对的原文。
  {title:"补齐导航缺口", action:"核完地点", purpose:"找出写了活动却没有定位的时段，给出定位前要核对的原文。",
    fields:[],
    plan:(c)=>{
      const gaps=c.slots.filter(s=>s.text&&!s.place);
      return gaps.length?gaps.map(s=>s.label+" 缺少地图点，先核实地点："+s.text):"没有缺少定位的活动";
    }},
  // 对照天气资料日期和出行日期，为未覆盖的日期生成补查任务。
  {title:"天气覆盖检查", action:"已查天气", purpose:"对照天气资料日期和出行日期，为未覆盖的日期生成补查任务。",
    fields:[],
    plan:(c)=>{
      const range=c.plan?.temporal_context?.date_range, weather=c.plan?.weather_context?.date_range;
      if(!range) return "缺少明确的出发日期";
      const pending=c.days.map(d=>new Date(Date.parse(range.start)+(d.day-1)*86400000).toISOString().slice(0,10))
        .filter(date=>!weather||date<weather.start||date>weather.end);
      return pending.length?pending.map(date=>date+" 未覆盖，出发前查 "+c.destination+" 当地预报"):"日期已覆盖，估计值仍需复核";
    }},
  // 按天查早午晚餐缺项，把缺少安排的餐次合并给当日负责人。
  {title:"用餐空档", action:"餐次已核对", purpose:"按天查早午晚餐缺项，把缺少安排的餐次合并给当日负责人。",
    fields:[],
    plan:(c)=>{
      const gaps=c.days.flatMap(day=>{
        const meals=c.meals.filter(m=>m.day===day.day);
        const missing=["breakfast","lunch","dinner"].flatMap((kind,i)=>meals.some(m=>m.meal_type===kind)?[]:[["早餐","午餐","晚餐"][i]]);
        return missing.length?["第"+day.day+"天缺 "+missing.join("、")+"，确认是否需要安排。"]:[];
      });
      return gaps.length?gaps:"每天都有三餐建议";
    }},
  // 检查未预留到场时间的预订，按日期列出需要补缓冲的项目。
  {title:"预订提前量排查", action:"已核对到场时间", purpose:"检查未预留到场时间的预订，按日期列出需要补缓冲的项目。",
    fields:[],
    plan:(c)=>{
      const missing=c.bookings.filter(b=>!b.buffer_minutes);
      return missing.length?missing.map(b=>b.date+" "+b.deadline.slice(0,5)+" 未留缓冲 · "+b.name+"，请确认是否需提前到达。"):"没有零提前量的预订";
    }},
  // 相同餐厅出现多笔预算时，对照人数和合计，避免重复预留。
  {title:"找重复餐费", action:"已核对人数", purpose:"相同餐厅出现多笔预算时，对照人数和合计，避免重复预留。",
    fields:[],
    plan:(c)=>{
      const lines=c.session.meal_budget_lines??[];
      const names=Array.from(new Set(lines.map(m=>m.name)));
      const repeats=names.flatMap(name=>{
        const group=lines.filter(m=>m.name===name);
        return group.length>1?[name+" 共 "+group.length+" 笔，合计 "+yuan(group.reduce((v,m)=>v+cents(m.per_person)*m.diners,0))+"。核对人数："+group.map(m=>m.diners).join("、")]:[];
      });
      return repeats.length?repeats:"没有同名的多笔餐费预算";
    }},
  // 用归档温差和低温估计对照已装物品，补充尚未确认的衣物。
  {title:"气温配装", action:"已查气温", purpose:"用归档温差和低温估计对照已装物品，补充尚未确认的衣物。",
    fields:[],
    plan:(c)=>{
      const w=c.plan?.weather_context;
      if(!w || w.temperature_low_c == null || w.temperature_high_c == null) return "尚无天气资料，请先查预报";
      const clothes=[w.temperature_low_c<12?"保暖外套":"透气上衣",w.temperature_high_c-w.temperature_low_c>=8?"可脱卸中层":"备用上衣"];
      return ["估计温差 "+(w.temperature_high_c-w.temperature_low_c)+"℃，先复核气温 "+w.temperature_low_c+" 至 "+w.temperature_high_c+"℃。",...clothes.filter(t=>!c.session.packed_items?.includes(t)).map(t=>"按清单名称未确认："+t+"，检查替代品。")];
    }},
  // 只检查后面还有活动的时段，按当前行程找到没有写离开时间的交接点。
  {title:"找缺失离场时间", action:"已核对离场", purpose:"只检查后面还有活动的时段，按当前行程找到没有写离开时间的交接点。",
    fields:[],
    plan:(c)=>{
      const actions=c.days.flatMap(day=>{
        const slots=c.slots.filter(s=>s.day===day.day&&s.text);
        return slots.slice(0,-1).flatMap((s,i)=>s.leave?[]:[s.label+" → "+slots[i+1].label+"，为"+(s.place?.name||s.text)+"补离场时间"]);
      });
      return actions.length?actions:"日内衔接均有离场时间";
    }},
];
