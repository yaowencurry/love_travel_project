import type { ActualExpense } from "../types";

export type BudgetAmount = {category: string; amount: number | null};

export const expenses: Record<string, string> = {
  transport: "交通", parking: "停车", charging: "充电", meal: "餐饮", hotel: "住宿", attraction: "门票", other: "其他"
};

/** 比较两份方案共同有价的分项，以分汇总差额，单边有价只展示缺口，明确零元仍参与。 */
export function compareBudgets(first: BudgetAmount[], second: BudgetAmount[]) {
  const amounts = (rows: BudgetAmount[]) => new Map(rows.map(row =>
    [row.category, row.amount === null ? null : Math.round(row.amount * 100)]));
  const left = amounts(first);
  const right = amounts(second);
  let delta = 0;
  let comparable = 0;
  const rows = [...new Set([...left.keys(), ...right.keys()])].map(category => {
    const before = left.get(category) ?? null;
    const after = right.get(category) ?? null;
    if (before !== null && after !== null) {
      delta += after - before;
      comparable++;
    }
    return {category, before, after};
  });
  return {delta, comparable, rows};
}

/** 逐笔按分累加；整趟上限只扣除实付，没有报价的分类仍然要从总额中扣除。 */
export function expenseComparison(entries: ActualExpense[], rows: BudgetAmount[], limit?: number | null) {
  const paid = new Map<string, number>();
  let total = 0;
  for (const entry of entries) {
    paid.set(entry.category, (paid.get(entry.category) ?? 0) + entry.cents);
    total += entry.cents;
  }
  return {
    remaining: limit == null ? null : Math.round(limit * 100) - total,
    categories: rows.flatMap(({category, amount}) => {
      const spent = paid.get(category) ?? 0;
      // 缺价且未发生消费的分类不占用列表，明确设为零的预算仍要参加超支判断。
      if (!spent && amount === null) return [];
      const planned = amount === null ? null : Math.round(amount * 100);
      return [{category, spent, planned, balance:planned === null ? null : planned - spent}];
    })
  };
}
