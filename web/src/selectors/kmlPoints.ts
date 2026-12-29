import type { MapPoint } from "../types";

/** GPX 只列出根下的独立航点，轨迹采样和扩展字段均不作为目的地。坐标为 WGS84。 */
export function gpxWaypoints(text:string):MapPoint[] {
  if (/<!DOCTYPE/i.test(text)) return [];
  const document = new DOMParser().parseFromString(text,"application/xml");
  const root = document.documentElement;
  if (root.localName!=="gpx" || document.querySelector("parsererror")) return [];
  const decimal = (raw:string|null)=>raw && /^[+-]?\d+(?:\.\d+)?$/.test(raw.trim()) ? Number(raw) : NaN;
  return Array.from(root.children).flatMap(node=>{
    if (node.namespaceURI!==root.namespaceURI || node.localName!=="wpt") return [];
    const lat = decimal(node.getAttribute("lat"));
    const lon = decimal(node.getAttribute("lon"));
    if (!(Math.abs(lat)<=90 && Math.abs(lon)<=180)) return [];
    const name = Array.from(node.children).find(child=>child.namespaceURI===root.namespaceURI && child.localName==="name")?.textContent?.trim() || `geo:${lat},${lon}`;
    return name.length<=240 ? [{name,lat,lon,crs:"WGS84" as const}] : [];
  });
}

/** 只解析单点地标，不解析线面、样式、外部链接或附件。导入内容始终作为纯文本显示。 */
export function kmlPoints(text: string): MapPoint[] {
  if (/<!DOCTYPE/i.test(text)) return [];
  const document = new DOMParser().parseFromString(text, "application/xml");
  if (document.documentElement.localName !== "kml" || document.querySelector("parsererror")) return [];
  const points: MapPoint[] = [];
  for (const marker of Array.from(document.getElementsByTagNameNS("*", "Placemark"))) {
    const children = Array.from(marker.children);
    const geometry = children.find(child => child.localName === "Point");
    const coordinates = geometry && Array.from(geometry.children)
      .find(child => child.localName === "coordinates")?.textContent?.trim();
    // KML 顺序为经度、纬度和可选的海拔。空串不能按数字 0 处理。
    if (!coordinates || !/^[+-]?\d+(?:\.\d+)?(?:,[+-]?\d+(?:\.\d+)?){1,2}$/.test(coordinates)) continue;
    const [lon, lat] = coordinates.split(",").map(Number);
    const name = children.find(child => child.localName === "name")?.textContent?.trim() || `geo:${lat},${lon}`;
    if (Math.abs(lon) > 180 || Math.abs(lat) > 90 || name.length > 240) continue;
    points.push({name, lon, lat, crs:"WGS84"});
  }
  return points;
}
