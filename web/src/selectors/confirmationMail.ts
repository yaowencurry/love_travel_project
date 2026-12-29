/** 仅提取第一段内嵌纯文本，限制 MIME 嵌套层数，跳过附件、HTML、转发邮件和未知编码。 */
export function confirmationMail(source: string, depth = 0): string {
  if (depth > 5) return "";
  const text = source.replace(/\r\n/g, "\n");
  const split = text.indexOf("\n\n");
  if (split < 0) return "";
  const headers = text.slice(0, split).replace(/\n[ \t]+/g, " ");
  const body = text.slice(split + 2);
  if (/^Content-Disposition:\s*attachment\b|;\s*(?:file)?name\*?=/im.test(headers)) return "";
  const type = headers.match(/^Content-Type:[ \t]*(.+)$/im)?.[1] ?? "text/plain";
  if (/^multipart\/(?:mixed|alternative|related)\b/i.test(type)) {
    const match = type.match(/;\s*boundary\s*=\s*(?:"([^"]+)"|([^;\s]+))/i);
    if (!match) return "";
    const marker = "--" + (match[1] ?? match[2]);
    let start = -1;
    const lines = body.split("\n");
    for (const [index, line] of lines.entries()) {
      const token = line.trimEnd();
      if (token !== marker && token !== marker + "--") continue;
      if (start >= 0) {
        const result = confirmationMail(lines.slice(start,index).join("\n"), depth + 1);
        if (result) return result;
      }
      if (token.endsWith("--")) break;
      start = index + 1;
    }
    return "";
  }
  if (!/^text\/plain(?:\s*;|$)/i.test(type)) return "";
  const charset = type.match(/;\s*charset\s*=\s*"?([^";\s]+)/i)?.[1];
  if (charset && !/^(utf-?8|us-ascii)$/i.test(charset)) return "";
  const encoding = headers.match(/^Content-Transfer-Encoding:\s*(\S+)/im)?.[1].toLowerCase() ?? "7bit";
  if (encoding === "7bit" || encoding === "8bit") return body.trim();
  if (encoding !== "base64" && encoding !== "quoted-printable") return "";
  // 先去掉软换行并还原字节，再严格解码 UTF-8，避免把错误编码误识别为地名。
  const binary = encoding === "base64" ? atob(body) : body.replace(/=\n/g, "")
    .replace(/=([0-9A-F]{2})/gi, (_, hex:string) => String.fromCharCode(parseInt(hex,16)));
  return new TextDecoder("utf-8",{fatal:true}).decode(Uint8Array.from(binary, char => char.charCodeAt(0))).trim();
}
