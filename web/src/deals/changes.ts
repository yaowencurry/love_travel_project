import { yuan, type Results } from "./types";

/** 上游返回的是一页样本。条目消失只说明不在新页，不能推断库存。 */
export function differences(previous: Results, current: Results) {
  // 来源或席别不同就不能宣称同一商品涨跌。
  if ((previous.source ?? "Trip.com") !== (current.source ?? "Trip.com"))
    return ["报价来源已变化，请按新来源核对价格。"];
  const lines: string[] = [];
  const now = new Map(current.offers.map((o) => [o.id, o]));
  for (const old of previous.offers) {
    const next = now.get(old.id);
    if (!next) {
      lines.push(old.title + " 本次未返回，库存待核实");
      continue;
    }
    if (old.basis !== next.basis) {
      lines.push(old.title + " 计价条件已变化，请重新核对");
    } else if (old.total !== next.total) {
      const delta =
        old.total != null && next.total != null ? next.total - old.total : null;
      lines.push(
        old.title +
          " " +
          (delta == null
            ? yuan(old.total) + " → " + yuan(next.total)
            : (delta > 0 ? "涨 " : "降 ") + yuan(Math.abs(delta))),
      );
    }
    if (old.availability !== next.availability)
      lines.push(old.title + " 库存状态有变，请回原页面核实。");
    now.delete(old.id);
  }
  if (now.size) lines.push("新增 " + now.size + " 个报价");
  return lines.length ? lines : ["本页价格和库存标记未变，最终以商品页为准。"];
}
