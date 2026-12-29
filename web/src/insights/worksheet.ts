/** 仅让规则附带的、列名清晰的样表进入表单编辑。普通句子保留原标点和换行。 */
export function sampleGrid(sample: string) {
  const [header, ...data] = sample.split("\n").map((line) => line.split(" "));
  if (
    header.length < 3 ||
    !header.every((label) => /^[\u4e00-\u9fff]+$/.test(label)) ||
    !data.length ||
    !data.every((line) => line.length === header.length)
  )
    return;
  return { header, data };
}

/** 表格单元格要能无损回填。保留顿号表示多人或多项，拒绝会导致错列的空格与逗号。 */
export function invalidField(header: string[], data: string[][]) {
  for (const [index, row] of data.entries()) {
    const column = row.findIndex((cell) => !cell.trim() || /[\s,，]/.test(cell));
    if (column >= 0)
      return "请检查第 " + (index + 1) + " 行的「" + header[column] + "」，不要留空或使用空格、逗号。";
  }
  return "";
}
export function rowText(header: string[], data: string[][]) {
  return [header, ...data].map((row) => row.join(" ")).join("\n");
}

/** 标题、分类、任务说明、表头均可检索，空白分隔多个关键字，输入英文大小写不敏感。 */
export function matchesQuery(query: string, parts: string[]) {
  const content = parts.join(" ").normalize("NFKC").toLowerCase();
  return query
    .trim()
    .normalize("NFKC")
    .toLowerCase()
    .split(/\s+/)
    .every((word) => content.includes(word));
}
