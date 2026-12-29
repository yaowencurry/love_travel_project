/** 从手工录入的单列金额取值。逐行拆分元和分，任一行错误都不返回部分小计。 */
export function expenseSum(text: string) {
  let cents = 0;
  let count = 0;
  for (const [index, raw] of text.split("\n").entries()) {
    const line = raw.trim();
    if (!line) continue;
    const parts = /^(\d+)(?:\.(\d{1,2}))?$/.exec(line);
    if (!parts) return {error:`第 ${index + 1} 行请填非负金额，最多两位小数。`};
    cents += Number(parts[1]) * 100 + Number((parts[2] ?? "").padEnd(2, "0"));
    // 与分项预算输入、服务端校验使用相同的单项上限，避免预览可用却无法保存。
    if (cents > 10000000000) return {error:"合计超过单项上限 1 亿元。"};
    count++;
  }
  return {count, amount:count ? cents / 100 : undefined};
}
