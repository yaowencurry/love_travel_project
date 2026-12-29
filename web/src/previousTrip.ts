import type { AgentSnapshot } from "./types";

/** 改排过程中只允许回看真正交付过的那一版。旧草稿和当前修改中的预算均不参与展示。 */
export function previousTrip(snapshots: AgentSnapshot[]) {
  for (let index = snapshots.length - 1; index >= 0; index--) {
    const entry = snapshots[index];
    if (entry.stage === "completed" && entry.itinerary.length) return entry;
  }
  return undefined;
}
