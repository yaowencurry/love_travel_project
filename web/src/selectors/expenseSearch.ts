import type { ActualExpense } from "../types";

/** 只对查询副本归一化，保留原始收据名称及序号，确保筛选后更正或删除仍命中原记录。 */
export function expenseSearch(entries: ActualExpense[], categories: Record<string,string>, query: string) {
  const normalize = (value: string) => value.normalize("NFKC").trim().toLowerCase();
  const keyword = normalize(query);
  // 金额仅按整数分精确匹配。保留原有用途、类别和日期的子串搜索。
  const price = /^¥?\s*(\d+)(?:\.(\d{1,2}))?元?$/.exec(keyword);
  const amount = price ? Number(price[1])*100 + Number((price[2] ?? "").padEnd(2,"0")) : null;
  const matches = entries.map((item, index) => ({ item, index }))
    .filter(({ item }) => !keyword || item.cents === amount || [item.label, categories[item.category], item.spent_on]
      .some(value => value && normalize(value).includes(keyword)));
  return { matches, cents: matches.reduce((sum, { item }) => sum + item.cents, 0) };
}
