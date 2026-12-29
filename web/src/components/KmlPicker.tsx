import { useState } from "react";
import type { MapPoint } from "../types";
import { gpxWaypoints, kmlPoints } from "../selectors/kmlPoints";

/** 文件只在本机读取。导入先列候选，用户选中后才更新外层的地点草稿。 */
export function KmlPicker({disabled, value, choose}: {
  disabled: boolean; value?: MapPoint; choose: (point: MapPoint) => void;
}) {
  const [points, setPoints] = useState<MapPoint[]>([]);
  const [reading, setReading] = useState(false);
  const [gpx,setGpx] = useState(false);
  const [error, setError] = useState("");
  // 按外层选中值回显，改用手动搜索或已存地点时自动撤销旧候选的选中状态。
  const selected = points.findIndex(point => point.name === value?.name && point.lon === value.lon
    && point.lat === value.lat && point.crs === value.crs);
  async function inspect(file: File) {
    setReading(true);
    setError("");
    setPoints([]);
    const waypoints = /\.gpx$/i.test(file.name);
    setGpx(waypoints);
    try {
      if (file.size > 1024 * 1024) throw new Error();
      const candidates = (waypoints ? gpxWaypoints : kmlPoints)(await file.text());
      if (!candidates.length) throw new Error();
      setPoints(candidates);
    } catch {
      setError(waypoints ? "无法读取 GPX，请选择含独立航点的文件（最多 1 MB）。" : "无法读取 KML，请选择含有效点位的 UTF-8 文件（最多 1 MB）。");
    } finally {
      setReading(false);
    }
  }
  return <details>
    <summary>从 KML 选择地点或导入 GPX 航点</summary>
    <input type="file" accept=".kml,.gpx" aria-label="从 KML 选择地点" title="支持 KML 和 GPX 航点" style={{maxWidth:"100%"}}
      disabled={disabled || reading} onClick={event => { event.currentTarget.value = ""; }} onChange={event => {
        const file = event.target.files?.[0];
        if (file) void inspect(file);
      }}/>
    {error && <p role="alert">{error}</p>}
    {!!points.length && <select aria-label={gpx ? "GPX 航点候选" : "KML 地点候选"} value={selected < 0 ? "" : selected} disabled={disabled}
      style={{width:"100%"}} onChange={event => choose(points[Number(event.target.value)])}>
      <option disabled value="">请选择地点（{points.length} 处）</option>
      {points.map((point,index) => <option key={index} value={index}>{point.name} · {point.lon},{point.lat}</option>)}
    </select>}
  </details>;
}
