import type { Profile, Trip } from "../coach/store";
import type { Offer, Results } from "./types";

/** 只输出预定义标签和本页商品标识。原始记忆、拒绝原因和档案名称不进入比价请求。 */
export type Match = { preferences: string[]; rejected: string[] };
const labels: [string, string][] = [
  ["免费取消", "cancel"],
  ["新开业", "new"],
  ["西湖", "lake"],
  ["直达", "direct"],
  ["直飞", "direct"],
  ["高评分", "rating"],
];
export function matchProfile(
  data: Results,
  profile: Profile | undefined,
  trip: Trip | undefined,
  today: string,
): Match {
  const preferences = new Set<string>();
  if (!profile?.enabled || trip?.ignore)
    return { preferences: [], rejected: [] };
  const task = data.query.kind === "hotel" ? "住宿" : "交通";
  for (const item of profile.entries) {
    if (!item.confirmed || !item.enabled || (item.until && item.until < today))
      continue;
    if (!["通用", data.query.destination, task].includes(item.scope)) continue;
    if (trip?.constraints.some((c) => c.startsWith("本次" + item.key + "改为")))
      continue;
    if (item.key === "预算") {
      const budget = /^全程\d+至(\d+)元$/.exec(item.text);
      if (budget && !preferences.has("budget")) {
        preferences.add("budget");
        preferences.add("cap-" + budget[1]);
      }
    }
    if (![task, task + "偏好", "酒店", "偏好"].includes(item.key)) continue;
    for (const value of item.text.split(/[，、,；]/)) {
      const hit = labels.find(([text]) => text === value.trim());
      if (hit) preferences.add(hit[1]);
    }
  }
  const rejected = data.offers
    .filter((o) =>
      trip?.picks.some(
        (p) => p.task === task && p.verdict === "拒绝" && p.name === o.title,
      ),
    )
    .map((o) => o.id);
  return { preferences: Array.from(preferences), rejected };
}

/** 资料缺失仅代表无法匹配。默认不以缺少偏好标签为由剔除报价。 */
export function affinity(o: Offer, tags: string[]) {
  const all = [...o.labels, o.title, o.address].join(" ");
  return tags.filter((v) =>
    v === "cancel"
      ? /免费取消|免費取消/.test(all)
      : v === "new"
        ? /NEWOPEN|新开业/.test(all)
        : v === "lake"
          ? all.includes("西湖")
          : v === "rating"
            ? (o.score ?? 0) >= 4.7
            : v === "direct"
              ? o.transfers === 0
              : false,
  ).length;
}
export function personalize(data: Results, match?: Match): Results {
  if (!match) return data;
  return {
    ...data,
    offers: data.offers
      .filter((o) => !match.rejected.includes(o.id))
      .sort(
        (a, b) =>
          affinity(b, match.preferences) - affinity(a, match.preferences),
      ),
  };
}
