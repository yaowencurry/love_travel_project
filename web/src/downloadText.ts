/** 文本在本机生成，给浏览器留出接管文件的时间后释放临时地址。 */
export function downloadText(filename: string, content: string, type = "text/plain") {
  const link = document.createElement("a");
  link.download = filename;
  link.href = URL.createObjectURL(new Blob([content], { type: `${type};charset=utf-8` }));
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(link.href), 30000);
}
