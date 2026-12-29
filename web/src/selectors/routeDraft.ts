import type { MapPoint } from "../types";
import { directDistance, mapNavigation } from "./mapNavigation";

export type RouteLeg = {point:MapPoint;km:number};
export const stationId = (point:MapPoint)=>JSON.stringify([point.crs ?? "WGS84",point.lon,point.lat,point.name]);

/** 重排、删除和恢复均重新计算每条边。拒绝相邻同站及无效坐标，不保留半条路线。 */
export function rebuildLegs(origin:MapPoint,stops:MapPoint[]) {
  const legs:RouteLeg[] = [];
  let previous = origin;
  for (const point of stops) {
    const km = directDistance(previous,point);
    if (km===null || km<=0) return null;
    legs.push({point,km});
    previous = point;
  }
  return legs;
}

/** 固定起终点和已有站序，只替换一条边，按未取整的直线增量选择插入处。 */
export function insertStop(origin:MapPoint,legs:RouteLeg[],point:MapPoint) {
  let best:{index:number;extra:number}|undefined;
  for (const [index,leg] of legs.entries()) {
    const first = directDistance(index?legs[index-1].point:origin,point);
    const second = directDistance(point,leg.point);
    if (!first || !second) continue;
    const extra = Math.max(0,first+second-leg.km);
    if (!best || extra<best.extra) best={index,extra};
  }
  return best;
}

/** 本机路线只保存地点标识。恢复时与最新地点逐一匹配，防止地点已删除仍提供旧导航。 */
export function restoreLegs(origin:MapPoint,points:MapPoint[],raw:string) {
  try {
    const ids:unknown = JSON.parse(raw);
    if (!Array.isArray(ids) || !ids.length) return null;
    const available = new Map(points.map(point=>[stationId(point),point]));
    const stops:MapPoint[] = [];
    for (const id of ids) {
      const point = available.get(id);
      if (!point) return null;
      stops.push(point);
    }
    return rebuildLegs(origin,stops);
  } catch {return null;}
}

/** 按同一当地时钟累加用户手填的路上与停留分钟，不从直线距离推断车程。 */
export function routeTimes(start:string,travel:string[],pause:string[]) {
  if (!/^([01]\d|2[0-3]):[0-5]\d$/.test(start)) return null;
  let elapsed = Number(start.slice(0,2))*60+Number(start.slice(-2));
  const times:string[] = [];
  for (const [index,minutes] of travel.entries()) {
    const rest = pause[index] || "0";
    if (!/^\d{1,4}$/.test(minutes) || !Number(minutes) || !/^\d{1,4}$/.test(rest)) return null;
    elapsed+=Number(minutes);
    const day = Math.floor(elapsed/1440);
    const prefix = day===0?"当天":day===1?"次日":`第 ${day+1} 天`;
    times.push(`${prefix} ${String(Math.floor(elapsed/60)%24).padStart(2,"0")}:${String(elapsed%60).padStart(2,"0")}`);
    elapsed+=Number(rest);
  }
  return times;
}

export function navigationText(origin:MapPoint,legs:RouteLeg[],mode:"walk"|"car") {
  return legs.map(({point},index)=>{
    const from = index?legs[index-1].point:origin;
    return `第 ${index+1} 段 · ${from.name} → ${point.name}\n${mapNavigation(point,mode,from)}`;
  }).join("\n\n");
}
