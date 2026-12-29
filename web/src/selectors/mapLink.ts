import type { MapPoint } from "../types";

/** 普通地名返回 null 继续搜索。链接只读取公开格式的坐标，不请求短链，不把整段地址发送到地图服务。 */
export function mapLinkPoints(input: string): MapPoint[] | null {
  const text = input.trim();
  if (!/^(?:[a-z][a-z\d+.-]*:)?\/\//i.test(text)) return null;
  let url: URL;
  try {
    url = new URL(text);
  } catch {
    return [];
  }
  if (url.protocol !== "https:" || !["www.google.com","maps.google.com","google.com"].includes(url.hostname)
      || url.username || url.password || url.port || url.searchParams.get("api") !== "1") return [];
  const points: MapPoint[] = [];
  function add(label: string, pair: string | null) {
    const match = pair?.trim().match(/^(-?\d{1,3}(?:\.\d+)?)\s*,\s*(-?\d{1,3}(?:\.\d+)?)$/);
    if (!match) return;
    const lat = Number(match[1]);
    const lon = Number(match[2]);
    if (Math.abs(lat) > 90 || Math.abs(lon) > 180) return;
    points.push({name:`${label} · ${lat},${lon}`, lat, lon, crs:"WGS84"});
  }
  // 仅取明确指定的搜索目标或路线节点，地图视窗中心不能当作目的地。
  if (/^\/maps\/search\/?$/.test(url.pathname)) add("搜索地点", url.searchParams.get("query"));
  if (/^\/maps\/dir\/?$/.test(url.pathname)) {
    add("起点", url.searchParams.get("origin"));
    url.searchParams.get("waypoints")?.split("|").forEach((point, index) => add(`途经点 ${index + 1}`, point));
    add("终点", url.searchParams.get("destination"));
  }
  return points;
}
