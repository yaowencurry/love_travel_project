import type { Search } from "./types";

/** 报价摘要与抽屉使用同一口径。0 岁是有效输入，人数和年龄都不能隐去。 */
export function guests(query: Pick<Search, "adults" | "ages">) {
  const adults = query.adults + " 位成人";
  return query.ages?.length
    ? adults + "，" + query.ages.length + " 位儿童（" + query.ages.join("、") + " 岁）"
    : adults;
}

/** 改人数时保留已有年龄。新增位置留空，-1 只用于本地未选状态，表单提交前必须补齐。 */
export function resizeAges(ages: number[], count: number) {
  return Array.from({ length: count }, (_, i) => ages[i] ?? -1);
}
