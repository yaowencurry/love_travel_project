import { useState } from "react";
import { trailStats } from "../selectors/trailStats";

/** 文件只在当前页面读取，保留统计结果，不上传或持久化坐标。 */
export function TrailReview() {
  const [result, setResult] = useState("");
  const [busy, setBusy] = useState(false);
  async function review(file: File) {
    setBusy(true);
    setResult("");
    try {
      if (file.size > 2 * 1024 * 1024) throw new Error("请选择 2 MB 以内的 GPX。");
      const {segments, km, climb, seconds} = trailStats(await file.text());
      const ascent = climb === null ? "海拔不全，无法计算爬升" : `累计爬升 ${Math.round(climb)} 米`;
      // 时间包含段内休息，不据此推断纯移动时间。
      const duration = seconds === null ? "时间缺失或无效，无法核算用时" : `段内用时 ${Math.floor(seconds/60)} 分 ${seconds%60} 秒（含休息）`;
      setResult(`${segments} 段 · 约 ${km.toFixed(2)} 公里 · ${ascent} · ${duration}`);
    } catch (error) {
      setResult(error instanceof Error ? error.message : "读取失败，请重选。");
    } finally {
      setBusy(false);
    }
  }
  return <details>
    <summary>核算 GPX 徒步轨迹</summary>
    <div className="meta-line">仅在本机读取 2 MB 以内的文件。分段累计球面距离，爬升未过滤海拔噪声。</div>
    <input aria-label="选择轨迹" type="file" accept=".gpx" disabled={busy} style={{maxWidth:"100%"}}
      onChange={event => {
        const file = event.target.files?.[0];
        event.target.value = "";
        if (file) void review(file);
      }}/>
    <div role="status">{busy ? "正在读取轨迹…" : result}</div>
  </details>;
}
