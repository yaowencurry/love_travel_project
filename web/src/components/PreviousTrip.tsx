import { previousTrip } from "../previousTrip";
import type { AgentSnapshot } from "../types";

/** 只读入口。修改成功时由正式行程替换，失败或暂停时不把新旧两版拼在一起。 */
export function PreviousTrip({ snapshots }: { snapshots: AgentSnapshot[] }) {
  const saved = previousTrip(snapshots);
  if (!saved) return null;
  return <details className="review-note">
    <summary>查看上次已完成的行程</summary>
    <p>本次修改尚未完成。下面是修改前的安排。</p>
    {saved.itinerary.map(day => <section key={day.day}>
      <strong>第 {day.day} 天 · {day.title}</strong>
      <p>上午 {day.morning}</p>
      <p>下午 {day.afternoon}</p>
      <p>晚上 {day.evening}</p>
    </section>)}
  </details>;
}
