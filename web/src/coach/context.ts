import type { Hints, Profile, Trip } from "./store";

/** 新字段独立保存在本机档案外层，不进入原有 guide 的档案序列化。 */
export type Companion={role:string; birthday:string; height:string};
export type PastTrip={id:string; destination:string; days:number};
export type Details={
  home:string; origin:string; companions:Companion[];
  style:string; spending:string; needs:string;
  family:boolean; history:boolean; location:boolean; past:PastTrip[];
};
export const emptyDetails:Details={home:"",origin:"",companions:[],style:"",spending:"",needs:"",
  family:false,history:false,location:true,past:[]};
export const labels={
  get_current_location:"所在城市与时区", get_user_profile:"出发地资料",
  get_travel_preferences:"旅行偏好", get_travel_companions:"常用同行人",
  search_travel_history:"历史行程", update_user_memory:"偏好候选",
};
export type Tool=keyof typeof labels;
export type Plan={tools:Tool[];keyword:string;include_spending?:boolean};
export type Results=Partial<Record<Exclude<Tool,"update_user_memory">,string[]>>;
export type LocalProfile={profile:Profile; trips:{[id:string]:Trip}; details?:Details; pendingHistory?:string[]; used?:{[id:string]:Tool[]}};

/** 只有当前档案可用且本次没有跳过时才允许读写。默认不共享同行人和历史。 */
export function allowed(row:LocalProfile|undefined,id:string,text:string,city:string):Tool[] {
  // 本地只声明可用能力。是否独自出行、希望读取资料或保存候选由工具选择模型判断。
  if(!row?.profile.enabled || row.trips[id]?.ignore) return [];
  const d=row.details??emptyDetails;
  const tools:Tool[]=[];
  if(city && d.location) tools.push("get_current_location");
  if(d.home || d.origin) tools.push("get_user_profile");
  if(d.style || d.spending || d.needs || row.profile.entries.some(m=>m.enabled&&m.confirmed) || row.profile.seen.length)
    tools.push("get_travel_preferences");
  if(d.family && d.companions.length) tools.push("get_travel_companions");
  if(d.history && d.past.some(t=>t.id!==id)) tools.push("search_travel_history");
  tools.push("update_user_memory");
  return tools;
}

/** 生日只用于本地计算周岁。未确定出行日期时标明是当前年龄，票务仍按出行日复核。 */
export function companionFact(person:Companion, today=new Date()) {
  const birth=new Date(person.birthday+"T00:00:00");
  const age=today.getFullYear()-birth.getFullYear()-Number(today.getMonth()<birth.getMonth() ||
    (today.getMonth()===birth.getMonth() && today.getDate()<birth.getDate()));
  return [person.role,age>=0&&age<=120?"目前"+age+"岁":"",person.height?person.height+"厘米":""].filter(Boolean).join("，");
}

/** 二次核对许可，模型不能自行拼接路径、传入其他档案 ID 或要求发送完整存储。 */
export function resolveTools(plan:Plan,available:Tool[],d:Details,hints:Hints,id:string,text:string,city:string) {
  const result:Results={};
  for(const tool of available) {
    if(!plan.tools.includes(tool)) continue;
    switch(tool) {
      case "get_current_location":
        if(city && d.location) result[tool]=[city,Intl.DateTimeFormat().resolvedOptions().timeZone];
        break;
      case "get_user_profile":
        result[tool]=[d.home&&"常住城市："+d.home,d.origin&&"常用出发地："+d.origin].filter(Boolean);
        break;
      case "get_travel_companions":
        if(d.family) result[tool]=d.companions.map(p=>companionFact(p)).filter(Boolean);
        break;
      case "get_travel_preferences":
        result[tool]=[d.needs&&"特殊需求："+d.needs,d.style&&"旅行喜好："+d.style,
          d.spending&&plan.include_spending?"消费偏好："+d.spending:"",...hints.preferences].filter(Boolean).slice(0,12);
        break;
      case "search_travel_history":
        if(d.history && text.includes(plan.keyword)) result[tool]=d.past.filter(p=>p.id!==id&&p.destination.includes(plan.keyword))
          .slice(0,5).map(p=>p.destination+"，"+p.days+"天（曾规划）");
        break;
    }
  }
  return result;
}
