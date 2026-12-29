import type { AgentSession, MapPoint } from "../types";

/** 从正北顺时针计算大圆初始方位。起点在极点、两点重合或对跖时方向不唯一。 */
export function initialBearing(origin:MapPoint, target:MapPoint) {
  const radians = Math.PI/180;
  const start = origin.lat*radians, end = target.lat*radians, delta = (target.lon-origin.lon)*radians;
  const east = Math.sin(delta)*Math.cos(end);
  const north = Math.cos(start)*Math.sin(end)-Math.sin(start)*Math.cos(end)*Math.cos(delta);
  if (Math.abs(origin.lat)===90 || Math.hypot(east,north)<1e-12) return "方向不定";
  const degrees = (Math.round(Math.atan2(east,north)/radians)+360)%360;
  const direction = ["北","东北","东","东南","南","西南","西","西北"][Math.round(degrees/45)%8];
  return `${direction} · ${degrees}°`;
}

/** 固定上午起点，互换下午和晚上时，两者间的直线距离相同，只需比较从上午出发的两条边。 */
export function shorterDayRoutes(session: AgentSession) {
  return session.snapshots.at(-1)?.itinerary.flatMap(({day}) => {
    const source = `${day}/afternoon`;
    const target = `${day}/evening`;
    const morning = session.slot_places?.[`${day}/morning`];
    const afternoon = session.slot_places?.[source];
    const evening = session.slot_places?.[target];
    if (!morning || !afternoon || !evening) return [];
    const before = directDistance(morning, afternoon);
    const after = directDistance(morning, evening);
    if (before === null || after === null || before - after < 0.1) return [];
    return [{day, source, target, km:(before - after).toFixed(1),
      names:[morning, evening, afternoon].map(place => place.name.split(" · ")[0]).join(" → ")}];
  }) ?? [];
}

/** 以坐标系和位置去重。同一车站在日程和预订中重复出现时只列一次。 */
export function distinctLocations(points: MapPoint[]) {
  const unique = new Map<string, MapPoint>();
  for (const point of points) {
    const key = `${point.crs ?? "WGS84"}/${point.lon}/${point.lat}`;
    if (!unique.has(key)) unique.set(key, point);
  }
  return Array.from(unique.values());
}

/** 地点簿和测距共用站点来源。旧追加记录来自高德，按原地图约定补上坐标系。 */
export function tripLocations(session:AgentSession) {
  return distinctLocations([
    ...Object.values(session.slot_places ?? {}),
    ...(session.reservations ?? []).map(booking=>booking.place),
    ...Object.values(session.imported_stops ?? {}).flat().map(point=>({...point,crs:"GCJ02" as const})),
  ]);
}

/** 跨坐标系或坐标无效的地点不参与排序，也不创建错误的双端导航链接。 */
export function nearbyLocations(points: MapPoint[], origin: MapPoint) {
  return points.flatMap(point => {
    const km = directDistance(origin, point);
    return point === origin || km === null ? [] : [{point, km}];
  }).sort((left, right) => left.km - right.km);
}

/** 从已知地点中选择会合点，优先缩短较远一方的距离，相同时比较两人的总距离。 */
export function meetingPoint(nearby: ReturnType<typeof nearbyLocations>, companion: MapPoint) {
  return nearby.flatMap(({point, km}) => {
    const other = directDistance(companion, point);
    if (point === companion || other === null) return [];
    return [{point, km, other, longest:Math.max(km, other)}];
  }).sort((left, right) => left.longest - right.longest ||
    (left.km + left.other) - (right.km + right.other))[0];
}

/** 断网时用半正矢公式近似计算球面距离。只作地点远近参考，不参与路线、预算或赶车计算。 */
export function directDistance(start: MapPoint, end: MapPoint) {
  if ((start.crs ?? "WGS84") !== (end.crs ?? "WGS84")) return null;
  if (![start, end].every(point => Number.isFinite(point.lon) && Number.isFinite(point.lat)
    && Math.abs(point.lat) <= 90 && Math.abs(point.lon) <= 180)) return null;
  const radians = (degrees: number) => degrees * Math.PI / 180;
  const halfChordSquared = Math.sin(radians(end.lat - start.lat) / 2) ** 2
    + Math.cos(radians(start.lat)) * Math.cos(radians(end.lat))
    * Math.sin(radians(end.lon - start.lon) / 2) ** 2;
  // 对跖点附近浮点舍入可能令平方略大于 1。
  return 2 * 6371 * Math.atan2(Math.sqrt(halfChordSquared), Math.sqrt(Math.max(0, 1 - halfChordSquared)));
}

/** 未指定起点时由地图客户端定位。双端路线由调用方先核对坐标系。 */
export function mapNavigation(place: MapPoint, mode: "walk" | "car", start?: MapPoint) {
  const query = new URLSearchParams({
    to: [place.lon, place.lat, place.name].join(","),
    coordinate: place.crs === "GCJ02" ? "gaode" : "wgs84",
    mode,
  });
  if (start) query.set("from", [start.lon, start.lat, start.name].join(","));
  return "https://uri.amap.com/navigation?" + query;
}

/** 只连接相邻时段的主地点，缺地点时不跳过活动。高德 URI 只能声明一种坐标系。 */
export function dayRoutes(day: number, places: Record<string, MapPoint> = {}) {
  const periods = ["morning", "afternoon", "evening"];
  const labels = ["上午", "下午", "晚上"];
  return periods.slice(1).flatMap((period, index) => {
    const start = places[`${day}/${periods[index]}`];
    const end = places[`${day}/${period}`];
    if (!start || !end || (start.crs ?? "WGS84") !== (end.crs ?? "WGS84")) return [];
    if (start.lon === end.lon && start.lat === end.lat) return [];
    return [{
      label: `${labels[index]} ${start.name.split(" · ")[0]} → ${labels[index+1]} ${end.name.split(" · ")[0]}`,
      href: mapNavigation(end, "car", start)
    }];
  });
}
