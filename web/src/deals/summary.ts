import { yuan, type Offer, type Results } from "./types";
import { guests } from "./guests";

/** 用户勾选的是互斥备选。只写可读的旅行事实，不把商品链接或内部编号带入对话。 */
export function quoteSummary(data: Results, items: Offer[]) {
  const q = data.query;
  const dates = q.start + (q.end ? " 至 " + q.end : "");
  const people = guests(q);
  const title =
    (q.origin ? q.origin + " → " : "") +
    q.destination +
    "，" +
    dates +
    "，" +
    people;
  const lines = items.map((o) => {
    const route = o.departure
      ? "，" +
        o.departure +
        " → " +
        o.arrival +
        " " +
        o.leave +
        " 至 " +
        o.reach
      : "";
    const issue = o.mismatch
      ? "，站点不一致"
      : o.availability === "SOLD_OUT" || o.availability === "UNAVAILABLE"
        ? "，不可用"
        : "";
    return (
      o.title + route + "，" + yuan(o.total) + "（" + o.basis + "）" + issue
    );
  });
  return [
    "请参考以下 " + (data.source ?? "Trip.com") + " 候选，" + title + "。",
    ...lines,
    "仅作选择参考，价格与库存待复核。不要累计互斥方案，不要代订。",
  ].join("\n");
}
