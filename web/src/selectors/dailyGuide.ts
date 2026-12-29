import type { AgentSnapshot, DayPlan, MealRecommendation, Reservation } from "../types";

const order = {breakfast:0, lunch:1, dinner:2, snack:3};

/** 只展示所选日的餐饮。推荐列表来自快照，不能原地排序或把没有餐食的日期向前挤。 */
export function dailyMeals(items: MealRecommendation[], day: number) {
  return items.filter(item => item.day === day && item.name.trim())
    .sort((a,b) => order[a.meal_type] - order[b.meal_type]);
}

export type StayLine = {label: string; name: string; detail: string};

/** 旧版没有逐晚字段。仅引用当天明确包含入住安排的原句，不推断酒店、价格或入住天数。 */
function stayExcerpt(day: DayPlan) {
  return [day.evening,day.afternoon,day.morning]
    .flatMap(text => text.split(/[。！？；\n]/))
    .map(line => line.trim())
    .find(line => /入住|夜宿|下榻|住宿区域/.test(line) && !/取消|无需|不用|不入住/.test(line));
}

/** 预订只记载到店日，不能把一次登记直接扩展到后续城市。新建议的酒店名必须与当晚引用匹配。 */
export function dailyStays(snapshot: AgentSnapshot, day: DayPlan, date: string, records: Reservation[]): StayLine[] {
  const hotels = records.filter(r => r.kind === "hotel" && r.day === day.day && (!date || r.date === date));
  if (hotels.length) return hotels.map(r => ({
    label:"已登记", name:r.name, detail:"最晚到店 "+r.deadline.slice(0,5)
  }));

  const stay = day.overnight;
  if (stay?.area.trim()) {
    const hotel = snapshot.hotel_options.find(q => q.kind === "hotel" && q.id === stay.hotel_quote_id);
    return [{label:"建议", name:hotel ? hotel.name+" · "+stay.area : stay.area, detail:stay.reason ?? ""}];
  }
  // 一日游和行程最后一天不自动追加一晚住宿。用户明确登记的到店记录仍然可见。
  if (!snapshot.itinerary.some(other => other.day > day.day)) return [];
  const excerpt = stayExcerpt(day);
  return excerpt ? [{label:"行程原文",name:excerpt,detail:""}] : [{label:"",name:"住宿区域待定",detail:""}];
}
