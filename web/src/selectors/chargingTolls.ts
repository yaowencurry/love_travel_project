import type { ChargingStop } from "../types";

/** 同一次选站的三条路线按分比较，不用路桥费估算替换已保存的交通预算。 */
export function chargingTolls(stop: ChargingStop): string {
  const direct = stop.direct.tolls_cny;
  const first = stop.arrival.tolls_cny;
  const last = stop.onward.tolls_cny;
  if (direct == null && first == null && last == null) return "";
  const price = (cents: number) => (cents / 100).toFixed(2) + " 元";
  const baseline = direct == null ? null : Math.round(direct * 100);
  // 任意一段待补都不能用另一段的单价作为整段经停费用。
  if (first == null || last == null) {
    return baseline == null ? "经停费用待补" : `直达 ${price(baseline)}，经停费用待补`;
  }
  const total = Math.round(first * 100) + Math.round(last * 100);
  if (baseline == null) return `经停 ${price(total)}，直达费用待补`;
  const difference = total - baseline;
  const comparison = difference === 0 ? "与直达相同" :
    `比直达${difference > 0 ? "多" : "少"} ${price(Math.abs(difference))}`;
  return `经停 ${price(total)}，${comparison}`;
}
