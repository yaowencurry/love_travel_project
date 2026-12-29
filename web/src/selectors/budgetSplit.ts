/** 将总分数拆为等额部分和余分，供按人和按日分配共同使用。 */
export function divideCents(totalCents: number, count: number) {
  return {base:Math.floor(totalCents / count), extra:totalCents % count};
}

/** 按人抵消已付与应付，按编号依次结算。只返回分值，不执行付款或声称转账次数最少。 */
export function settlement(due: number[], paid: number[]) {
  if (paid.length !== due.length) return null;
  const balances = paid.map((amount, index) => amount - due[index]);
  if (balances.reduce((sum, amount) => sum + amount, 0) !== 0) return null;
  const transfers = [];
  for (let from = 0; from < balances.length; from++) {
    for (let to = 0; balances[from] < 0 && to < balances.length; to++) {
      if (balances[to] <= 0) continue;
      const cents = Math.min(-balances[from], balances[to]);
      transfers.push({from, to, cents});
      balances[from] += cents;
      balances[to] -= cents;
    }
  }
  return transfers;
}

/** 按整数份额分配实付。先向下取整，再按小数余数从大到小补分，同余时按人员顺序处理。 */
export function weightedCents(totalCents: number, shares: string[]) {
  if (!Number.isSafeInteger(totalCents) || totalCents < 0 || shares.length < 2 ||
      shares.some(value => !/^[1-9]\d{0,2}$/.test(value))) return null;
  return proportionalCents(totalCents,shares.map(Number));
}

/** 账本仍沿用原先的份数限制。聚餐按原价分值分配实付，未参与点菜的人份额为零。 */
export function proportionalCents(totalCents:number,weights:number[]) {
  const shares=weights.map(value=>BigInt(value));
  const totalShares = shares.reduce((sum, value) => sum + value, 0n);
  if (!totalShares) return weights.map(()=>0);
  const portions = shares.map((value, index) => {
    const numerator = BigInt(totalCents) * BigInt(value);
    return { index, cents: Number(numerator / totalShares), remainder: Number(numerator % totalShares) };
  });
  const extra = totalCents - portions.reduce((sum, part) => sum + part.cents, 0);
  const amounts = portions.map(part => part.cents);
  portions.sort((left, right) => right.remainder - left.remainder || left.index - right.index);
  for (const part of portions.slice(0, extra)) amounts[part.index] += 1;
  return amounts;
}

/** 对已知预算按分均摊。余下的每一分只分配给一人，避免每个人都向上取整。 */
export function budgetSplit(totalCents: number, travelers: number): string {
  if (!Number.isSafeInteger(travelers) || travelers < 2) return "";
  const {base,extra} = divideCents(totalCents,travelers);
  const amount = (base / 100).toFixed(2);
  // 可以整除时沿用原提示。存在余分时仅提示人数和金额，不假定实际付款人。
  return extra
    ? `${extra} 人各 ${((base + 1) / 100).toFixed(2)} 元，${travelers - extra} 人各 ${amount} 元`
    : `${amount} 元/人`;
}
