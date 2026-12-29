import { directDistance } from "./mapNavigation";
import type { MapPoint } from "../types";

/** 只处理 GPX 的实际轨迹段，不混入路线规划点、途经标记或扩展字段。 */
export function trailStats(text: string) {
  if (/<!DOCTYPE/i.test(text)) throw new Error("请使用无文档类型声明的 GPX。");
  const xml = new DOMParser().parseFromString(text, "application/xml");
  const root = xml.documentElement;
  if (root.localName !== "gpx" || xml.querySelector("parsererror")) throw new Error("无法读取 GPX。");
  const children = (node: Element, tag: string) => Array.from(node.children)
    .filter(item => item.localName === tag && item.namespaceURI === root.namespaceURI);
  // 空属性不能被 Number 转为零，否则会把缺失坐标误判成赤道或本初子午线。
  const decimal = (raw?: string | null) => raw && /^[+-]?(?:\d+\.?\d*|\.\d+)$/.test(raw.trim()) ? Number(raw) : NaN;
  let km = 0, climb = 0, segments = 0, complete = true;
  // 用时与海拔分别判定完整性。只累加段内相邻时间差，不将无记录的段间空档算作徒步。
  let elapsed = 0;
  for (const segment of children(root, "trk").flatMap(track => children(track, "trkseg"))) {
    const points = children(segment, "trkpt");
    if (points.length < 2) continue;
    segments++;
    // 每段重新设起点，GPS 断点之间既不连线也不累计爬升。
    let previous: MapPoint | undefined;
    let altitude = NaN;
    let lastTime = NaN;
    for (const point of points) {
      const current = {name:"轨迹点", lat:decimal(point.getAttribute("lat")), lon:decimal(point.getAttribute("lon"))};
      const height = decimal(children(point, "ele")[0]?.textContent);
      const timestamp = children(point,"time")[0]?.textContent?.trim() ?? "";
      const time = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(timestamp) ? Date.parse(timestamp) : NaN;
      if (previous) elapsed += time >= lastTime ? time-lastTime : NaN;
      lastTime = time;
      if (!Number.isFinite(height)) complete = false;
      if (previous) {
        const distance = directDistance(previous, current);
        if (distance === null) throw new Error("轨迹点坐标无效，请核对文件。");
        km += distance;
        if (complete) climb += Math.max(0, height - altitude);
      }
      previous = current;
      altitude = height;
    }
  }
  if (!segments) throw new Error("未找到至少含两个点的轨迹段。");
  return {segments, km, climb:complete ? climb : null, seconds:Number.isFinite(elapsed) ? Math.round(elapsed/1000) : null};
}
