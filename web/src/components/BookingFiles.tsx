import { useState } from "react";
import { Button, Input } from "antd";
import { documentNames, downloadDocument } from "../localDocuments";
import { documentMatch } from "../selectors/documentMatch";

/** 仅展开时获取当前行程的文件名，每次重开重新读取，避免继续显示已改名或移除的凭证。 */
export function BookingFiles({plan, name}: {plan: string; name: string}) {
  const [query, setQuery] = useState(name);
  const [names, setNames] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const found = names.filter(filename => documentMatch(filename, query));
  async function refresh() {
    setBusy(true);
    setError("");
    setNames([]);
    try {
      setNames(await documentNames(plan));
    } catch {
      setError("请检查浏览器本机存储权限。");
    } finally {
      setBusy(false);
    }
  }
  return <details onToggle={event => {if (event.currentTarget.open) void refresh();}}>
    <summary>查找本机凭证</summary>
    <p className="meta-line">按文件名查找本次旅行的 PDF，请自行核对票面信息。可在参考页的本机资料夹添加。</p>
    <Input aria-label="凭证文件名" placeholder="清空可查看全部文件" allowClear
      value={query} onChange={event => setQuery(event.target.value)}/>
    {error && <div role="alert">{error}</div>}
    {/* 空资料夹需要先添加文件，换关键词只对已有资料有效。 */}
    {!error && !found.length && <div role="status">{busy ? "正在查找…" :
      names.length ? "未找到凭证，可换关键词。" : "本机资料夹暂无文件，请先到参考页添加 PDF。"}</div>}
    {found.map(filename => <div key={filename}>
      <Button type="link" style={{whiteSpace:"normal", height:"auto", overflowWrap:"anywhere", maxWidth:"100%"}}
        onClick={() => void downloadDocument(plan, filename).catch(() => setError("下载失败，请重新展开查找。"))}>
        {filename}
      </Button>
    </div>)}
  </details>;
}
