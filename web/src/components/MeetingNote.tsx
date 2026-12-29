import { useState } from "react";
import { Button, Input } from "antd";
import type { Reservation } from "../types";
import { bookingKinds, departureEstimate } from "../selectors/reservationTiming";
import { mapNavigation } from "../selectors/mapNavigation";
import { downloadText } from "../downloadText";

/** 只接收一条预订，避免把整趟行程、费用或其他订单带入会合说明。 */
export function MeetingNote({booking}: {booking: Reservation}) {
  const [landmark, setLandmark] = useState("");
  // 接站人只需要时间、地点和手填的地标。精简分享同时移除预订名称、原始时间及导航坐标。
  const [minimal,setMinimal] = useState(false);
  const estimate = departureEstimate(booking, 0);
  if (!estimate) return null;
  const timing = bookingKinds[booking.kind].timing;
  const message = [
    !minimal && `${booking.name} · ${booking.date} ${booking.deadline.slice(0,5)} ${timing}`,
    `建议会合时间：${estimate.arrive}`,
    `地点：${booking.place.name}`,
    landmark.trim() && `集合位置：${landmark.trim()}`,
    // 导航链接可能包含坐标，下载前展示完整内容，精简模式同步移除。
    !minimal && mapNavigation(booking.place, "walk"),
  ].filter(Boolean).join("\n");
  return <details>
    <summary>准备会合说明</summary>
    <label><input type="checkbox" checked={minimal} onChange={event=>setMinimal(event.target.checked)}/>只分享会合时间和地点</label>
    <Input aria-label="集合位置补充" placeholder="例如：东广场 2 号门" maxLength={120}
      value={landmark} onChange={event => setLandmark(event.target.value)}/>
    {landmark.length >= 120 && <span role="status">已达 120 字上限，请检查集合位置是否完整。</span>}
    <p style={{whiteSpace:"pre-wrap",overflowWrap:"anywhere"}}>{message}</p>
    <div className="meta-line">{minimal ? "不附订单名称或导航链接，请检查手填内容。" : "文件会附上高德导航链接。请核对后自行转发。"}</div>
    <Button size="small" onClick={() => downloadText("会合说明.txt", message)}>下载会合说明</Button>
  </details>;
}
