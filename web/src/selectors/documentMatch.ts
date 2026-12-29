/** 文件名查找不读取 PDF 内容。车次、航班号按字母数字边界核对，避免把 G12345 当作 G1234。 */
export function documentMatch(name: string, query: string) {
  const term = query.normalize("NFKC").trim().toLowerCase();
  const stem = name.normalize("NFKC").toLowerCase().replace(/\.pdf$/, "");
  if (/^(?:[a-z]{1,2}|[a-z]\d|\d[a-z])\d+$/.test(term)) {
    return stem.split(/[^a-z0-9]+/).includes(term);
  }
  return stem.includes(term);
}
