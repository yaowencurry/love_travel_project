/** 使用整数和十进制位数计算，外币最多三位小数，人民币兑换比例最多六位小数。 */
export function foreignAmount(amount: string, rate: string, reverse = false) {
  const source = /^(\d{1,12})(?:\.(\d{1,3}))?$/.exec(amount.trim());
  const exchange = /^(\d{1,8})(?:\.(\d{1,6}))?$/.exec(rate.trim());
  if (!source || !exchange) return null;
  const scaled = (match: RegExpExecArray, digits: number) =>
    BigInt(match[1] + (match[2] ?? "").padEnd(digits, "0"));
  // 反向报价直接相除，避免先截断倒数再换算造成分差。两种方向都只在最后一步取整到分。
  const units = scaled(source, 3);
  const price = scaled(exchange, 6);
  if (!price) return null;
  const cents = reverse ? (units * 100000n + price / 2n) / price : (units * price + 5000000n) / 10000000n;
  if (cents < 1n || cents > 10000000000n) return null;
  return `${cents / 100n}.${String(cents % 100n).padStart(2,"0")}`;
}
