/** 从其他清单粘贴时只处理明确的行首标记，保留数量、负温度和型号。 */
export function tidyPackingList(draft: string): string {
  const items = new Set<string>();
  for (const line of draft.split(/\r?\n/)) {
    // Markdown 任务框常在列表符号之后。已打包标记不跟随物品进入下一次旅行。
    const name = line.trim()
      .replace(/^(?:[-*+•]|\d+[.)、])\s+/, "")
      .replace(/^(?:\[[ xX]\]|[☐☑])\s+/, "")
      .trim();
    if (name) items.add(name);
  }
  // 与归档的去重规则保持一致，首次出现的顺序决定导出顺序。
  return [...items].join("\n");
}
/** 只整理文件中的新行，保留用户草稿中的原始符号、顺序和空行。 */
export function appendPackingFile(draft: string, text: string): string {
  const existing = new Set(draft.split("\n").map(item => item.trim()).filter(Boolean));
  const incoming = tidyPackingList(text.replace(/\r\n?/g, "\n")).split("\n")
    .filter(item => item && !existing.has(item));
  if (!incoming.length) throw new Error("文件中没有新物品。");
  // 与保存接口的原始行数及单行字符限制一致，超限时整份拒绝，避免静默截断。
  const merged = [draft.trimEnd() ? draft : "", ...incoming].filter(Boolean).join("\n");
  if (merged.split("\n").filter(line => line.trim()).length > 100 ||
      incoming.some(item => [...item].length > 120 || /[\x00-\x08\x0b-\x1f\x85\u2028\u2029]/.test(item))) {
    throw new Error("清单最多 100 件，每件限一行、120 字，请检查文件。");
  }
  return merged;
}

