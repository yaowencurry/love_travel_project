import type { ActualExpense } from "./types";

/** 仅读取本应用导出的两种表头和单行格式，带引号的用途可含逗号和双引号。任何坏行都拒绝整份文件。 */
export function expenseRows(text: string, categories: Record<string, string>) {
  const [header, ...lines] = text.replace(/^\uFEFF/, "").replace(/\r?\n$/, "").split(/\r?\n/);
  const base = "类别,用途,实付金额（元）";
  const dated = header === base + ",消费日期";
  if ((!dated && header !== base) || !lines.length || lines.length > 1000) {
    throw new Error("请使用旅行实付账本导出的 CSV，限 1 至 1000 笔。");
  }
  return lines.map((line, index) => {
    const match = /^"([^"]+)","((?:[^"]|"")*)",(\d{1,9}\.\d{2})(?:,(\d{4}-\d{2}-\d{2}|))?$/.exec(line);
    const category = Object.keys(categories).find(key => categories[key] === match?.[1]);
    const label = match?.[2].replaceAll('""', '"').trim();
    const price = match?.[3];
    const date = match?.[4] ?? "";
    const invalid = new Error(`第 ${index + 2} 行格式、金额或日期无效。`);
    if (!category || !label || label.length > 80 || !price || Number(price) <= 0 || Number(price) > 100000000
        || dated !== (match?.[4] !== undefined)) throw invalid;
    if (date) {
      const parsed = new Date(date + "T00:00:00Z");
      if (!Number.isFinite(parsed.valueOf()) || !parsed.toISOString().startsWith(date)) throw invalid;
    }
    return { category, label, price, date };
  });
}

/** 有消费日期时追加日期列，未填写时沿用原格式。文本双引号成对转义，公式前缀按文本处理。 */
export function expenseCsv(entries: ActualExpense[], categories: Record<string, string>) {
  const quote = (value: string) => {
    const prefix = /^\s*[=+\-@＝＋－＠]/u.test(value) ? "\t" : "";
    return `"${prefix}${value.replaceAll('"', '""')}"`;
  };
  const dated = entries.some(entry => entry.spent_on);
  const rows = entries.map(({ category, label, cents, spent_on }) =>
    [quote(categories[category] ?? category), quote(label), (cents / 100).toFixed(2),
      ...(dated ? [spent_on ?? ""] : [])].join(",")
  );
  // BOM 方便桌面表格识别中文，金额保持数值格式，避免合计行参与再次求和。
  return `\uFEFF类别,用途,实付金额（元）${dated ? ",消费日期" : ""}\r\n` + rows.join("\r\n") + "\r\n";
}

